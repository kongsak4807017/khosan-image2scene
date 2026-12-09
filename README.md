# KHOSAN Image2Scene

**Portable procedural scene authoring, evidence-bound production, and AI-agent skills.**

This checkout combines the portable Image2Scene core with the previously separate `production/image-assist-world` pipeline. It keeps the newer image-to-sculpt bridge and capability documentation. It is not a promise that a single photograph reveals hidden geometry, that an AI-generated reference is measured ground truth, or that every GPU and external model is already supported.

ภาษาไทย: [ติดตั้งบนเครื่องใหม่](docs/PORTABLE_SETUP_TH.md) · [ความสามารถโดยละเอียด](docs/IMAGE2SCENE_CAPABILITIES_TH.md) · [ดัชนีงานพัฒนาและข้อจำกัด](docs/DEVELOPMENT_INDEX.md)

## Start on a new machine

Prerequisites: Git or an extracted source ZIP, Python 3.10+ (3.12 is the tested reference), and internet for the first package/browser installation. The repository remains private: use your authorized GitHub login. The initial demo needs no API key, external model, font download, TTS, Blender or Oriverse account.

```sh
git clone https://github.com/kongsak4807017/khosan-image2scene.git
cd khosan-image2scene
python bootstrap.py --install --browser chromium
python bootstrap.py --demo --serve
```

On systems where Python is named `python3`, use that command. Windows users may run `START_IMAGE2SCENE.bat`; macOS/Linux users may run `./start-image2scene.sh`. These launchers install the declared dependencies and start the authored demo. Installation is explicit and can download packages and Chromium. `--dry-run` prints commands without executing them.

The preview binds only to `127.0.0.1`; stop it with Ctrl+C. Each demo creates a new timestamped output, not an overwrite of a prior master.

```sh
python bootstrap.py --check
python bootstrap.py --install --browser msedge
```

`msedge`/`chrome` use a separately installed browser. For an installed-environment diagnostic use `.venv/Scripts/python.exe bootstrap.py --check` on Windows or `.venv/bin/python bootstrap.py --check` on macOS/Linux. A successful diagnostic is not a GPU or human-art approval.

## AI agents: read this first

Read [`AGENTS.md`](AGENTS.md), then [the portable router skill](.agents/skills/khosan-image2scene/SKILL.md). Specialist skills include [Art Director Harness](.agents/skills/art-director-harness/SKILL.md) and [Image-to-Sculpt Bridge](.agents/skills/image-to-sculpt-bridge/SKILL.md). `CLAUDE.md` and `GEMINI.md` point to the same repository contract. These are local instructions, not an automatically installed ChatGPT cloud skill or a live MCP connection.

A useful first instruction to an agent:

> Read AGENTS.md and the khosan-image2scene skill. Inspect this checkout and run the environment check. Set up its isolated environment, build Training Lodge without cloud APIs, run CPU tests and the six-view browser verifier, and report exact output paths and failed gates. Preserve original assets and do not grant human approval or publish media.

## What is in the canonical package

| Area | Entry point | Actual scope |
|---|---|---|
| Procedural scene generation | `pipeline/map_scene_builder.py` | Weave-compatible scene data and editable WebGL2 geometry/materials |
| Architectural fixture | `movie2scene.weave_facade` | Six objects, six cameras, object/part IDs, support rays and localized parameter edits |
| Multi-view quality | `art_director_harness.py`, `multi_angle_critic.py` | Source/revision checks, rendered evidence and seven independent gates |
| Material authoring | `pipeline/material_ir.py`, `material_rag.py` | Portable material descriptions and target-specific emitters; target parity must be tested |
| Reference-first production | `production/reference_first.py` | Reference bundles bound to fixed source, cameras and geometry |
| Image Assist/material review | `production/image_assist.py`, `material_review.py` | Review plans, bounded patches, holdout views and scope checks |
| Asset/RAG/world | `production/asset_library.py`, `world.py` | Provenance, rig/bind contracts, deterministic environment and reusable descriptors |
| Timeline and output | `production/timeline.py`, `master.py`, `qa.py` | Deterministic shot/action timing, review cuts, picture-lock and media checks |
| Sculpt intake | `.agents/skills/image-to-sculpt-bridge` | `field.npz` to PLY with explicit axis/scale; not automatic image-fitting proof |
| Gaussian/SfM preparation | `movie2scene/gaussian_bridge` | Capture/schema/pose/provenance checks and bounded COLMAP planning; not a completed 3DGS training service |

## Reproducible examples

Activate `.venv` or invoke its Python explicitly for these commands.

### Training Lodge: offline geometry and six-view QA
```sh
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/runs/training_lodge
python -B -m movie2scene.verify_weave_facade workspace/runs/training_lodge --browser-channel chromium
```
Outputs include `facade.html`, `facade.weave.json`, `facade_build.json`, `qa/six_views.jpg`, object/part-ID images, `qa/facade_uhd.jpg`, and `qa/verification.json`. The QA report deliberately leaves art review open.

### Rain Porch and Sandstone Archive: authored production pilots
```sh
python -B -m production plan projects/pilots/rain_porch/project.weave.json
python -B -m production build projects/pilots/rain_porch/project.weave.json workspace/runs/rain_porch
python -B -m production build projects/pilots/sandstone_archive/project.weave.json workspace/runs/sandstone_archive
python -B -m production review workspace/runs/rain_porch --browser-channel chromium
```
Read [executable pilot instructions](docs/production/EXECUTABLE_PILOTS_TH.md), [reference-first workflow](docs/production/REFERENCE_FIRST_TH.md), and [Image Assist/world guide](docs/production/IMAGE_ASSIST_WORLD_TH.md). Master rendering requires FFmpeg and the actual picture-lock/review conditions. Neither cloning nor running tests approves a final film.

## Verification
```sh
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s movie2scene/tests -v
python -B -m unittest discover -s .agents/skills/image-to-sculpt-bridge/tests -v
```
[Portable CI](.github/workflows/portable-build.yml) defines Windows/Linux/macOS CPU builds and a Chromium smoke job. A configured matrix is not a passed matrix: inspect the actual Actions run for the commit you use.

[Local verification receipt](docs/releases/2026-12-09-portable-verification.json) records the new Windows checks: 32 core tests, 40 Movie2Scene tests, and a real six-view Edge/WebGL2 run from an isolated source copy. It is not a clean-OS installation test. Historical pilot results remain explicitly historical in their own documents.

## Boundaries

No credentials, original reference photographs, proprietary font files, model weights, Character Studio presets, commercial media or approved episode masters are bundled by default. The original machine's local-only extensions and optional research paths must not be assumed to be canonical; consult the development index. Preserve upstream/per-file licenses. This consolidation does not create a blanket license for third-party content or change repository visibility.

Pure 3D geometry, source identity, rendered appearance, physical motion, audio accuracy and independent human approval are separate requirements. Report them separately.
