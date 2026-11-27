# Anime reference code — CPU only

This folder is executable documentation, not an enabled production rendering feature.

Run from the repository root with Node.js 22+:

```bash
node --test docs/production/anime/reference/contract.test.mjs
node docs/production/anime/reference/validate.mjs
```

No npm install is required. The CLI is read-only and reports `production_ready: false` and `renderer_executed: false` even for a valid contract.

## Files

- `contract.mjs`: strict semantic validation, frame clock, coordinates, ID bytes, keyed RNG, style resolution, capability and gate policies.
- `contract.test.mjs`: negative cases and deterministic CPU tests.
- `contract.schema.json`: JSON Schema 2020-12 structural layer. Cross-record semantics remain in contract.mjs.
- `pilot.contract.json`: 360-frame/24fps/portrait design fixture. Names are not bound to actual scene resources.
- `validate.mjs`: validates a given fixture without rendering or writing files.

## Boundaries

`UNBOUND_DESIGN_FIXTURE` is intentional. Do not change it to VERIFIED or add the fixture directly to the current scene JSON and claim integration. Implement binding and the renderer adapter from the plan first.

The ID codec returns bytes. Normalize by 255 only at the GPU attachment boundary. Zero is reserved for GPU clear/background, although CPU round-trip tests include it.

The RNG is non-cryptographic. It makes a sample a function of seed/object/sample key, not the order in which frames were visited.

The role helper currently supports exact object override followed by material mapping. Part overrides are a planned extension, not present here.

`chooseTarget` checks policy using caller-supplied capability metadata. It does not create a WebGL context, compile a shader or prove framebuffer completeness. Native Oriverse is deliberately rejected until an adapter has been implemented and independently verified.

`assessGates` only checks metadata policy. `artifacts_verified` is always false because this function does not read files, authenticate reviewers, inspect frames or compute evidence hashes. A production verifier must do that before release. Synthetic hashes in unit tests are not real evidence.

## Optional structural-schema check

With the Python jsonschema package available in an isolated test environment:

```bash
python -c "import json; from pathlib import Path; from jsonschema import Draft202012Validator; p=Path('docs/production/anime/reference'); s=json.loads((p/'contract.schema.json').read_text()); Draft202012Validator.check_schema(s); Draft202012Validator(s).validate(json.loads((p/'pilot.contract.json').read_text())); print('schema and fixture valid')"
```

This package does not install that dependency into the production environment. See `../VALIDATION.json` for what was actually checked during publication, and `../05_QA_ACCEPTANCE_TH.md` for the additional production checks still required.
