---
name: khosan-image2scene
description: "Use for KHOSAN Image2Scene setup on a new machine, procedural Weave/WebGL2 scenes, reference-guided scene authoring, material review, image-to-sculpt intake, Movie2Scene experiments, and evidence-bound delivery. Start with the packaged offline example and preserve native source, voice, rights and human review gates."
---

# KHOSAN Image2Scene — portable agent entry point

## Read order
1. Repository `AGENTS.md`, `README.md`, and `docs/PORTABLE_SETUP_TH.md`.
2. `docs/IMAGE2SCENE_CAPABILITIES_TH.md` for the capability map; distinguish historical receipts from tests on this checkout.
3. `docs/DEVELOPMENT_INDEX.md` for canonical modules, source branches, experimental scope and excluded assets.
4. The relevant specialist skill: `.agents/skills/art-director-harness/SKILL.md` or `.agents/skills/image-to-sculpt-bridge/SKILL.md`.
5. The actual input/project manifest and its source/rights record before generation or rendering.

This skill is a filesystem instruction. It does not install a ChatGPT cloud capability, enable MCP access, authenticate another program, or grant permission to publish media.

## New-machine workflow
Run commands from the repository root. Resolve paths from the checkout, never from `C:/KHOSAN` or another developer's home.

```text
python bootstrap.py --check
python bootstrap.py --install --browser chromium
python bootstrap.py --demo --serve
```

Installation downloads the declared Python packages and optionally Chromium into a local environment. The demo requires no AI API key, original reference image, external character model, TTS or paid service. Internet is needed for the initial installation, not for the generated Training Lodge scene. Existing Chrome/Edge may be selected with `--browser chrome` or `--browser msedge`; this does not install those browsers.

For unattended verification, use the environment interpreter explicitly (`.venv/Scripts/python.exe` on Windows, `.venv/bin/python` elsewhere):

```text
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s movie2scene/tests -v
python -B -m movie2scene.weave_facade --object-plan movie2scene/examples/training_lodge.object-plan.json --out-dir workspace/runs/training_lodge
python -B -m movie2scene.verify_weave_facade workspace/runs/training_lodge --browser-channel chromium
```

Never claim a GPU is verified because a package import passes. Inspect the emitted six-view images, object/part-ID images, support probes, localized-edit results and actual timing report.

## Route by task
| Task | Canonical entry | Required qualification |
|---|---|---|
| Editable architectural scene | `movie2scene.weave_facade` and Training Lodge object plan | Authored fixture, not reconstructed unseen geometry |
| Multi-shot procedural location | `python -m production plan/build/review` | Review before picture lock/master |
| Reference-first look | `production prepare-reference/record-look/bind-reference/compare-look` | Generated reference is not an observed source frame |
| Material refinement | `production material-review/material-candidate/material-compare` | Keep cameras/geometry fixed; holdout views, no fabricated improvement scores |
| Asset/RAG/world reuse | `production asset-register/asset-query/world-plan` | Verify rights, rig/bind signature, anchors and units |
| Sculpt field | image-to-sculpt specialist and `convert_field.py` | Field-to-mesh is not proof of image-fitting quality |
| Video/SfM/3DGS experiments | `movie2scene/gaussian_bridge` and development index | Reject degenerate geometry, unknown provenance and untrained weights |
| Optional branch studies | development index, branch README and tests | Opt-in; do not replace canonical runtime |

## Production sequence
Brief and provenance -> blueprint/scale/coordinate contract -> object plan -> deterministic geometry/materials -> fixed cameras -> multi-view evidence -> localized revision -> motion/contact tests where applicable -> independent human art/listening review -> authorized export.

Use project/set/object/shot IDs and SHA256 receipts. Preserve original models, narration and accepted masters. Convert Weave cm/Z-up to WebGL metres/Y-up once: `(x, y, z) -> (x, z, -y) * 0.01`.

## Non-negotiable reporting
- Separate SOURCE_AVAILABLE, CPU_TESTED, BROWSER_RENDERED, GPU_MEASURED, HUMAN_APPROVED and RELEASE_READY.
- Never pass a reference-image plane or billboard off as reconstructed 3D.
- A similarity target in an old ledger is not an achieved measurement.
- Hashes prove byte identity, not licensing, aesthetics, physical correctness or human approval.
- Static Motion/Interaction N/A does not approve an animated actor or physics assembly.
- Reference images, trained models, Character Studio presets, third-party fonts, audio and episode masters are not bundled by default.
- Full capture, external service use and publication require their own authorization. Do not overwrite TTS or approved masters.

## Return to the user
Report exact revision, command, test count, output path, actual image/video evidence, failed gates and next action. Do not say all platforms are supported until those platforms have run the relevant tests. Keep the user's channel identity rather than imposing a universal horror, anime or news appearance.
