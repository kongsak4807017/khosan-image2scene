# Static native scene manifest v1

Author a JSON file in this checkout. Start from [garden_shelter.json](../../examples/scenes/garden_shelter.json) for a ribbed canopy and crescent seat, or [wayfinding_corner.json](../../examples/scenes/wayfinding_corner.json) for a trail junction, raised directional symbols and a fan bench. Both use the same compiler, geometry helpers and WebGL2 emitter. Neither needs owner inputs.

The [Draft 2020-12 schema](../../schemas/scene-v1.schema.json) describes structural constraints. Run `load_scene` or `validate_scene` as well. Python checks duplicate JSON keys on disk, finite numbers, integer token types, budgets, references, IDs, profiles, geometry and world bounds. The implementation uses the standard library for validation. Building also requires the existing Agent Kit renderer dependencies.

## Complete small manifest

Every listed field is required. A shape has exactly the fields of its own variant. All dimensions except `world_size_m` use Weave centimetres, with Z up and the ground in XY. Negative Y is toward the front camera in this example. The ground is authored geometry when desired.

```json
{
  "schema": "khosan.scene/1",
  "id": "reading_perch",
  "seed": 42,
  "coordinates": "weave_cm_zup",
  "art_profile": "natural_daylight_v1",
  "features": ["static"],
  "world_size_m": [6, 6],
  "materials": {
    "stone": {"slot": 13, "albedo_linear": [0.44, 0.4, 0.35], "roughness": 0.75, "metallic": 0},
    "timber": {"slot": 15, "albedo_linear": [0.5, 0.19, 0.07], "roughness": 0.5, "metallic": 0}
  },
  "cameras": [
    {"name": "front", "eye_cm": [70, -220, 90], "target_cm": [0, 0, 31], "fov_deg": 42},
    {"name": "end", "eye_cm": [-155, -123, 117], "target_cm": [0, 0, 30], "fov_deg": 48}
  ],
  "objects": {
    "perch": {
      "role": "primary",
      "position_cm": [0, 0, 0],
      "parts": [
        {"id": "foot", "material": "stone", "collision": true,
         "shape": {"type": "slab", "profile_cm": [[-38,-16],[38,-16],[42,0],[38,16],[-38,16],[-42,0]],
                   "base_z_cm": 0, "height_cm": 40, "bevel_cm": 1.2}},
        {"id": "seat", "material": "timber", "collision": true,
         "shape": {"type": "box", "center_cm": [0,0,43], "size_cm": [111,44,6],
                   "bevel_cm": 1, "pitch_deg": 0}},
        {"id": "lip", "material": "timber", "collision": false,
         "shape": {"type": "sweep", "points_cm": [[-52,14,49],[-28,18,49],[0,19,49],[28,18,49],[52,14,49]],
                   "width_cm": 5, "height_cm": 6}}
      ]
    }
  }
}
```

## Limits and interpretation

- Use UTF-8 JSON, at most 1 MiB. Scene IDs, object and material keys, part IDs, material references and camera names match `^[a-z][a-z0-9_]{0,47}$` in full. The renderer interpolates names into HTML and JavaScript comments. Arbitrary labels, HTML, code, file references, shader overrides and texture URLs have no fields here.
- `seed` is an integer from 0 to 2147483647. The only accepted feature array is `["static"]`. The seed goes to the native renderer. Shape commands are explicit and deterministic.
- `world_size_m` is [width, depth], each 2–80 metres, centered at the origin. Geometry must fit the horizontal footprint and Z from −100 to 1100 cm after object translation. Position, local point and slab base components are in [−8000, 8000] cm. Box bounds account for pitch. Sweep bounds conservatively pad every axis by half the section diagonal.
- Supply 2–6 cameras with unique names and distinct eye positions at the emitter's 0.001 cm precision. Each eye and target component is in [−10000, 10000] cm. The eye and target must be at least 10 cm apart with at least 1 cm horizontal separation. Vertical FOV is 20–90 degrees, emitted to 0.01 degree. WebGL uses metres, Y up, with `(x, y, z) → (x, z, −y) × 0.01`. The native runtime converts the geometry. The adapter converts cameras and the sun direction.
- Supply 1–4 named materials. Each has one distinct integer `slot` in 13, 15, 16, 17. These slots preserve authored linear RGB, roughness and metallic in the native shader. Other slots specialize or override channels. Use all declared materials. `metallic` is in [0, 1]. The selected profile bounds each linear albedo channel and roughness. Names describe the finish for authors and evaluation. They do not load a texture recipe.
- Supply 1–64 keyed objects, each with 1–128 ordered parts, at most 512 parts total. Roles are `primary`, `secondary`, `ground` and `detail`, with at least one primary object. A role records intent. Visibility needs an actual render. Each local part ID is unique within its object. Global part IDs are `object.part`. Material references must resolve and `collision` must be a JSON boolean.
- Objects are compiled in key order and parts in authored order. Pick IDs use the first 24 bits of SHA-256 of the ASCII object or global part ID. Both object and part picks reserve `0x000000` for no pick and `0xfafa80` for the native semantic background. A reserved code or collision across either set fails validation. Rename the conflicting ID.

### Native shapes

| Type | Exact local geometry and additional checks |
| --- | --- |
| `box` | `center_cm` and full `size_cm` are XYZ triples. Sizes are 1–8000 cm. `pitch_deg` rotates about local Y through the center, from −180 to 180 degrees. `bevel_cm` must meet the profile minimum and be at most 100 cm and 22% of the shortest size, matching the actual native bevel clamp. |
| `sweep` | `points_cm` has 2–64 ordered XYZ triples. The renderer joins capped rectangular sections along this sampled polyline. `width_cm` and `height_cm` range from the profile minimum to 500 cm. Adjacent points and points two samples apart must be separated by at least 0.1 cm. Near reversals with cosine below −0.99 fail. Sample bends smoothly and check for twisting or local overlap. |
| `slab` | `profile_cm` has 3–32 distinct XY pairs in strictly convex counterclockwise order without a repeated endpoint. `height_cm` is 1–1200 cm above `base_z_cm`. `bevel_cm` ranges from the profile minimum to 100 cm. Leave at least 0.01 cm between the two rim bevels and keep the inset smaller than each vertex's distance to the vertex mean. Outer and inset rings must pass the same convexity check, with edges at least 0.01 cm and all other vertices more than 0.001 cm left of each edge. The helper emits a four-ring native `cage`. |

## Art profiles

The two IDs select checked-in JSON files. Each profile drives the sky, sun, fog, exposure, palette check, bevel and sweep limits. Angles use Weave azimuth from +X toward +Y and elevation above XY. Exposure is applied once at round 8. The manual prompts in `human_review` cover distinct visual decisions for each look.

| Profile | Albedo per channel | Roughness | Min bevel / sweep dimension in cm | Lighting and review emphasis |
| --- | --- | --- | --- | --- |
| [natural_daylight_v1](../../profiles/natural_daylight_v1.json) | 0.012–0.90 | 0.20–0.96 | 0.12 / 0.6 | Cool daylight at elevation 48°. Inspect shaded timber, silhouettes, joins and contact shadows. |
| [warm_editorial_v1](../../profiles/warm_editorial_v1.json) | 0.015–0.86 | 0.25–0.92 | 0.20 / 0.8 | Warm horizon at elevation 27°. Check focal contrast, separation of warm materials, edge highlights and long shadows. |

## Python entry points

```python
# khosan.scene_contract
load_scene(path: Path, root: Path = ROOT) -> dict
validate_scene(data: dict, root: Path = ROOT) -> dict
compile_scene(data: dict, root: Path = ROOT) -> dict
load_profile(name: str, root: Path = ROOT) -> dict

# khosan.scene_build
build(manifest: str, run: str, root: Path = ROOT) -> dict
verify_inputs(stage: Path, root: Path = ROOT, *, portable: bool = False) -> dict
```

`ROOT` is the checkout path from `khosan.core`. Loading accepts a project-relative path or an absolute path inside that root. Loading and validation return independent copies of the authored dictionary. Compilation validates again. It returns `schema`, `id`, `seed`, `source_sha256`, the six signatures below, `objects` keyed by ID and the native `parts` list. Each object records `role`, `object_pick`, `part_ids`, `geometry_sha256` and `collision_sha256`. Each part carries `id`, `owner`, `object_pick`, `part_pick`, `origin`, `material`, `slot`, `shape` and `collision`.

```python
from pathlib import Path
from khosan.core import ROOT
from khosan.scene_contract import load_scene, compile_scene
from khosan.scene_build import build, verify_inputs

manifest = "examples/scenes/garden_shelter.json"
run = "workspace/runs/garden-001"
source = load_scene(Path(manifest))
compiled = compile_scene(source)
receipt = build(manifest, run)
assert verify_inputs(ROOT / run) == receipt
```

Both build arguments must be project-relative. Choose a fresh directory below `workspace/runs/`. Use portable path components with ASCII letters, digits, spaces, underscores, hyphens or dots. Avoid trailing spaces/dots, device names, traversal, drive prefixes, streams, symlinks and junctions. Existing destinations raise `FileExistsError`. Invalid inputs raise `ValueError` or a filesystem error. After directory creation a failed build preserves the directory and records `failure.json` when possible. A new attempt needs a new path.

### Evidence and signature scope

`build` returns the `khosan.scene-build/1` receipt written last to `scene_receipt.json`. Protected artifacts are exact input snapshots `source.json` and `profile.json`, the native `compiled.json`, and `scene.html` from `pipeline.map_scene_builder.emit_standalone_webgl2_html(..., weave_facade=...)`. The facade carries `source_sha256`, `provenance_sha256`, `seed` and `parts`. The source hash covers the parsed manifest and full selected profile. The provenance hash binds the original project-relative path and both byte hashes in the emitted HTML. Its input is the compact UTF-8 JSON array `[manifest, manifest_sha256, profile_sha256]`. Structural hashes use compact sorted-key UTF-8 JSON. The receipt's `artifacts` maps filenames to byte SHA-256. `source_hashes_lf` binds the manifest, profile, schema, dependency lock, adapter, CLI entry and dispatch modules (including `khosan/cli_cd.py`), imported local modules, runtime JS and template with CRLF normalized to LF.

| Signature | Hashed inputs |
| --- | --- |
| `geometry_sha256` | Ordered native part IDs, origins and shapes |
| `collision_sha256` | The same records filtered to collision-enabled parts |
| `picking_sha256` | Ordered part IDs, object picks and part picks |
| `material_sha256` | Full palette and ordered part-to-material bindings |
| `camera_sha256` | Authored camera array |
| `lighting_sha256` | Selected profile's lighting block |

`verify_inputs` accepts a relative or in-root absolute stage path under `workspace/runs/` and returns the checked receipt. It recompiles and re-emits in temporary storage, comparing the receipt and all four artifacts without modifying the run. By default the original manifest, selected profile and matching engine source tree must be present.

For evidence copied into a fresh checkout, call `verify_inputs(stage, root, portable=True)`. If the original manifest is absent, replay reads the run's bounded `source.json` and retains the original manifest path and hashes as provenance. A changed or invalid live manifest still fails. Both modes require the exact profile snapshot to match the selected checkout profile and check the engine source inventory. Neither mode restores missing files. A changed receipt alone cannot authorize a different input path or snapshot. Hashes establish internal consistency. Authenticity against replacement of an entire run requires an independently trusted record.

### Acceptance limits

The native template retains its detail, wear, shadow and volumetric passes. Volumetric occupancy approximates up to 32 of the largest upright boxes at least 50 cm tall with bases at or below 50 cm and tops above ground. These proxies only feed skylight. Native shadows use the actual mesh. This route does not bake curved UV recipes or fibres, animate or rig objects, or use photo planes.

Collision flags select meshes for native vertical support probes. Swept side winding can yield underside hits, so the examples disable sweep collision. The box helper makes chamfer strips without watertight corner patches. Geometry hashes describe source commands. They cannot establish mesh closure, gameplay collisions, physical contact, interaction, performance, camera visibility or visual quality. Keep browser checks, human review, revision decisions and production authorization separate.
