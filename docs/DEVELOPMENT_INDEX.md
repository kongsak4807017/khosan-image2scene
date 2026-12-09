# Image2Scene development index

## Canonical portable package
The repository root is the portable entry point. `production/`, the two authored pilot projects and matching pipeline updates were consolidated from `production/image-assist-world` at `0a87da8f9c8afc0eab2660c8281ae01a35d31a7e`. Newer main content at `eb4326b6efb7f45ee027102e43ef9acf19352bae`, including the image-to-sculpt skill and capability guide, is preserved. Shared files are reconciled, not a wholesale reset to the older production branch.

Core ownership: scene/compiler/material helpers in `pipeline/`; authored façade and SfM/3DGS intake in `movie2scene/`; multi-shot planning, look, assets, timeline, QA and mastering in `production/`; actual fixture data in `projects/pilots/` and `movie2scene/examples/`; AI entry contracts in `.agents/skills/`.

## Development source revisions
These references preserve provenance and remain separate from proof of current native runtime integration.

| Branch | Pinned commit | Intended subject |
|---|---|---|
| production/image-assist-world | 0a87da8f9c8afc0eab2660c8281ae01a35d31a7e | Canonical production, reference-first, asset/world/material review |
| production/reference-first | 04b74d682a993eaed021757f61c7d430a6fff50e | Earlier reference-first stage |
| production/cinematic-pilot | bab61151534983135b60a11dc22901a03cd09267 | Earlier multi-shot pilot stage |
| review/harness-next-20261130 | 3278c6a2dced5fb531ee2ab138fbd441268633a5 | HarnessNext review/contract experiment |
| codex/image2scene-city10-real-render | 7f6e8bb70766750139292180cbdda49a0bd2e3f7 | Anime-city build/preview/render experiment |
| codex/anime-reference-o6wtDPVkKqI | 2a54109789c081cfbacecfdcb92924aef3b55375 | Reference-derived anime study |
| feat/anime10-cloud-pilot-20261128 | 547c420ab1671f008ad7d9830bd02878acced30a | Earlier anime city pilot |
| feat/reference-first-rf01-20261128 | eb7a9d227390f675c961eb4837db668b1540d20e | RF01 contract work |
| feat/tb01-tb02-cloud-prep-20261127 | f532480c12e25cd308c90b3a0c0fb71fc94a7ce4 | Texture-bombing/batching preparation |

Never report branch discovery as successful integration, a completed film or measured visual quality. Read the selected source, tests and current evidence before activation.

## Scope of local-source audit
The Windows Image2Scene installation additionally contains broader image/VLM drivers, Blender character/controller generators, Movie2Scene orchestration, native scene/contact adapters and episode-specific experiments. They are not all dependencies of the canonical offline demo. The consolidation audit must list source availability separately from portable execution status; do not infer that every file on that machine is present here.

Exclude credentials, .env, private account configuration, node_modules, virtual environments, caches, model weights, proprietary fonts, original reference footage, generated character bundles with embedded assets, and approved episode masters from automatic source publication. Source generators and documented asset contracts are the portable replacement for copying a developer's entire environment. Third-party repositories keep their own licensing and pinned revision; this project does not silently relicense them.

## Current evidence boundary
The new local proof ran the portable package in a separate temporary source tree containing no original workspace, with paths containing spaces. It used the existing Windows Python packages and Edge, not a newly provisioned operating system. The first isolation attempt omitted docs/production/production_harness.contract.json and failed two tests; including that declared runtime contract fixed the package-copy test. No production gate was weakened.

The 32+40 tests and six-view check in the release receipt are scoped technical evidence. Native Oriverse deployment, trained Gaussian reconstruction, arbitrary-photo fidelity, complete character animation, all-platform GPU performance, full movie approval and rights clearance remain separate.
