# Start here — KHOSAN Agent Kit A-D

**Goal:** a new AI can build and inspect the authored training scene without old chats, owner photographs or `C:\\KHOSAN` paths. This does not certify equivalent artistic skill across AI models.

## 1. Confirm revision and scope

Use branch `feature/agent-kit-cd-20261216`, or an explicitly reviewed immutable commit from it. A/B remains available at `8fbf1cca0bf5b90a885e312ce2d458d74b2c26ad`. Run `git rev-parse HEAD` and `git status --short`. Read [AGENTS.md](AGENTS.md). Do not assume default `main` contains this work. No automatic merge, production export or publishing.

## 2. Create an isolated environment

Reference Python: **3.12**. Node is needed for native-source geometry tests (tested Node 24.20.0). No API key, Blender, Oriverse service or C++ compiler is required for the training route. Git is needed for revision/inventory commands; a GitHub account with repository access is required if the repository is private.

Windows PowerShell, from repository root:

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-agentkit.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency install failed' }
& $py -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
& $py -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw 'Browser install failed' }
& $py -B -m khosan docs-check
& $py -B -m khosan doctor
```

Linux/macOS shell (commands supported; actual verification platforms are recorded in the A/B receipt):

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-agentkit.lock && \
.venv/bin/python -m pip check && \
.venv/bin/python -m playwright install chromium
.venv/bin/python -B -m khosan docs-check
.venv/bin/python -B -m khosan doctor
```

A new Linux host may additionally need OS browser libraries (`playwright install --with-deps chromium`). That may require administrator permission; do not auto-elevate or modify system dependencies without permission. First installation downloads packages/browser. After setup, demo/verify need no external provider or owner media. `requirements-agentkit.lock` pins the complete mandatory Python dependency set of this profile; it is not a universal wheel-hash or GPU-driver lock. Do not silently upgrade a missing version.

### Restricted Windows TEMP / fully local browser cache

In the actual DevSpace clean-clone test, the first browser install could not create a directory in the system TEMP (`EPERM`). No privilege escalation was used. The following project-local alternative was verified. Run these in the same PowerShell session before browser installation AND later browser verification:

```powershell
New-Item -ItemType Directory -Force workspace/install-tmp | Out-Null
$env:TEMP = (Resolve-Path workspace/install-tmp).Path
$env:TMP = $env:TEMP
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path (Get-Location).Path 'workspace/browser-install'
& $py -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw 'Local browser install failed' }
```

These variables affect this shell/session, not global Windows settings. In a new shell set the same local cache variable again before `verify`, or explicitly select an installed browser channel. Do not silently substitute an unrecorded browser. Workspace installation caches are ignored by Git and contain no owner assets.

## 3. Build a NEW training run

Use the venv Python for all commands. On Windows the commands below become `& $py -B -m ...`; on Linux use `.venv/bin/python -B -m ...`.

```bash
python -B -m khosan demo --run workspace/runs/training-001
python -B -m khosan verify --run workspace/runs/training-001
```

Outputs: `facade.html`, `starter_receipt.json`, materials and source-root buffer; after verification, `qa/report.json` and captured PNGs. Each output directory is immutable; use `training-002` to retry after changes. A failed or interrupted run is preserved, never silently reused.

Verification uses bundled Chromium and explicitly requests SwiftShader software WebGL2. For a separately installed browser use `--browser msedge` or `--browser chrome`; this is a different recorded environment, not an invisible fallback. It checks source/geometry identity, six views, PBR/fibre toggles, shadow behavior and frame-0/120 loop. Inspect the PNGs as well. A pass is **training engineering smoke**, not all seven production Art Director gates or a GPU speed certification.

To inspect interactively, open `facade.html`; for HTTP preview, run `python -m http.server 8765 --bind 127.0.0.1 --directory workspace/runs/training-001` and open `http://127.0.0.1:8765/facade.html`. Stop the server when finished. Do not expose it publicly.

## 4. Run source checks

```bash
python -B -m khosan test --profile portable
node --test tests/test_weave_curve_uv_native_r10.mjs
```

The portable profile explicitly excludes four original Joni-dependent modules and lists them as `NOT_RUN_REQUIRES_PRIVATE_INPUTS`, never PASS. Their tests remain unchanged. `python -m khosan test --profile all` runs all root modules and must fail when those owner references are missing. The initial clean-clone full-root run observed four setUpClass errors for exactly this reason; these are not hidden or counted as portable successes. This Git branch's Movie2Scene package suite must run from repository root with `python -B -m unittest discover -s movie2scene/tests -q`; the old workstation's cwd advice does not apply to these package imports. Do not total overlapping targeted/full tests as distinct cases.

## 5. Owner scene is a separate route

```bash
python -B -m khosan assets --pack joni-r11-owner
python -B -m khosan knowledge --route owner-r11
```

A clean clone should report owner inputs missing and exit 2. This is expected; training can still run. Request the exact files through an authorized owner-supplied pack. See [ASSETS](docs/agentkit/ASSETS.md). Do not fake checksums, skip photo validation or relabel the training lodge as Joni.

## 6. Find relevant knowledge, not all knowledge

```bash
python -B -m khosan knowledge --route curved-wood
python -B -m khosan knowledge --route fibre-shadows
python -B -m khosan knowledge --output workspace/runs/knowledge-index.json
```

The index inspects bounded Git-tracked text, preserves all files, and reports exact duplicates/legacy mentions. It is NOT a semantic proof that every research statement is consistent. Current routing and explicit rulings are in [CONFLICT_RESOLUTIONS](docs/agentkit/CONFLICT_RESOLUTIONS.md).

## 7. New scenes and observed handoff (C/D)

After the same environment is ready, use `python -m khosan knowledge --route scene-authoring` and read [Scene Manifest v1](docs/agentkit/SCENE_MANIFEST.md). Author JSON only, then:

```bash
python -B -m khosan scene validate --manifest examples/scenes/garden_shelter.json
python -B -m khosan scene build --manifest examples/scenes/garden_shelter.json --run workspace/runs/garden-001
python -B -m khosan scene verify --run workspace/runs/garden-001
```

`scene.html`, `source.json`, `profile.json`, `compiled.json` and `scene_receipt.json` describe this independent run; QA captures beauty and native IDs from every registered camera. Read capability limits before adding unsupported features. The general static grammar does not silently route to Joni or rewrite the engine.

For reproducible tasks, use `python -m khosan knowledge --route handoff-benchmark` and the [D protocol](docs/agentkit/BENCHMARK_PROTOCOL.md). Keep `task run` attempts immutable and inspect `evidence.zip`. A complete pilot requires three NEW sessions per provider, common task/prompt/engine/environment fingerprints and explicit observation of help/retries. CI fixture success is not proof of a model solving an unseen brief. Missing transcripts or another usable provider are blockers, not assumed passes.
