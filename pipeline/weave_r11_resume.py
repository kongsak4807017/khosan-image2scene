"""R11: additive R10-to-lit-fibre bridge; never rewrites R9/R10 or masters.

R10 files are local, not bundled in PR #8. This module refuses absent or stale
inputs instead of reconstructing those files from a handoff. Native/GPU/art
acceptance is separate from successful source assembly.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import importlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import statistics
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SWEEPS = frozenset({
    'Balcony.fascia_curve', 'Balcony.rail_3',
    'EntryStair.rail_3', 'SpiralStair.helix_rail_3',
})
# The actual modules present in PR #8; do not use the absent *_light_r9 module.
MODULE_BLOBS = {
    'pipeline.weave_native_fibre_derivative': '5b03e72603d89250793109bc5edd8828f9559818',
    'pipeline.weave_fibre_lighting_r9': '6971d9f7d370ff6200e1d81f629830be26d1ff1f',
}
MAX_BYTES = 16 * 1024 * 1024
EXPECTED_CAGES = frozenset([
    'Balcony.curved_deck', 'Roof.back_gable_negative', 'Roof.back_gable_positive',
    'Roof.front_gable_negative', 'Roof.front_gable_positive',
] + [f'SpiralStair.tread_{i:02}' for i in range(1, 17)])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require_sha(value: Any, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError(label + ': invalid SHA256')
    return value


def confined(root: Path, relative: Path) -> Path:
    root = root.resolve()
    supplied = str(relative)
    windows = PureWindowsPath(supplied)
    relative = Path(supplied.replace('\\', '/'))
    if (relative.is_absolute() or windows.drive
            or '..' in relative.parts or '..' in windows.parts):
        raise ValueError('Use a project-relative path without traversal')
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Path or symlink escaped project root')
    return path


def leaf(folder: Path, name: Any) -> Path:
    if (not isinstance(name, str) or not name or name in {'.', '..'}
            or any(c in name for c in '/\\:') or Path(name).is_absolute()):
        raise ValueError('Manifest member must be a plain filename')
    path = (folder / name).resolve()
    if path.parent != folder.resolve():
        raise ValueError('Manifest member symlink escaped source folder')
    return path


def read_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise FileNotFoundError('Required source file missing: ' + str(path))
    if path.stat().st_size > MAX_BYTES:
        raise ValueError('Source exceeds bounded input size: ' + str(path))
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError('Source grew beyond bounded input size')
    return data


def parse_json(raw: bytes, label: str) -> dict:
    def reject_constant(value):
        raise ValueError('Non-finite JSON constant: ' + value)
    def unique(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError('Duplicate JSON key: ' + key)
            obj[key] = value
        return obj
    result = json.loads(raw, parse_constant=reject_constant, object_pairs_hook=unique)
    if not isinstance(result, dict):
        raise ValueError('Expected a JSON object: ' + label)
    return result


def read_json(path: Path) -> dict:
    return parse_json(read_bytes(path), str(path))


def embedded_context(html: str) -> dict:
    marker = 'const KH_MATERIAL_CONTEXT = '
    if html.count(marker) != 1:
        raise ValueError('Missing or ambiguous embedded material context')
    tail = html.split(marker, 1)[1].lstrip()
    obj, end = json.JSONDecoder().raw_decode(tail)
    if not isinstance(obj, dict) or not tail[end:].lstrip().startswith(';'):
        raise ValueError('Invalid embedded material context declaration')
    return obj


def inspect_inputs(root: Path, curve: Path, receipt: Path, base: Path, fibres: Path) -> dict:
    """Validate lineage and root bytes without importing/building/rendering anything."""
    root = root.resolve()
    html_path, receipt_path, base_dir, fibre_dir = [
        confined(root, p) for p in (curve, receipt, base, fibres)]
    snapshots = {}
    def data(path):
        path = path.resolve()
        if not path.is_relative_to(root):
            raise ValueError('Source metadata symlink escaped project root')
        raw = read_bytes(path)
        snapshots[path] = raw
        return raw
    def document(path):
        return parse_json(data(path), str(path))
    c = document(receipt_path)
    if c.get('schema') != 'khosan.weave-curve-uv/2':
        raise ValueError('Require actual R10 /2 receipt; R9 is not an acceptable substitute')
    for key in ('packed_native_stream_modified', 'colliders_changed',
                'source_weave_changed', 'native_master_changed'):
        if c.get(key) is not False:
            raise ValueError('R10 source preservation contract failed: ' + key)
    b = document(base_dir / 'material_derivative_receipt.json')
    ctx = document(base_dir / 'weave_material_context.json')
    scene = document(base_dir / 'facade_build.json')
    fib = document(fibre_dir / 'fibre_manifest.json')
    original = leaf(base_dir, b.get('derivative_html'))
    html_bytes = data(html_path)
    baseline = data(original)
    if sha(html_bytes) != require_sha(c.get('result_html_sha256'), 'R10 result'):
        raise ValueError('R10 HTML SHA mismatch')
    if sha(baseline) != require_sha(b.get('derivative_html_sha256'), 'baseline'):
        raise ValueError('Baseline HTML SHA mismatch')
    if c.get('source_html_sha256') != b['derivative_html_sha256']:
        raise ValueError('R10 parent is not the supplied baseline')
    context_sha = require_sha(ctx.get('context_sha256'), 'context')
    if c.get('context_sha256') != context_sha or b.get('context_sha256') != context_sha:
        raise ValueError('Material context revision mismatch')
    if ctx.get('target') != 'WEAVE_CONTEXT_ONLY' or ctx.get('pure_3d_zero_photo_plane') is not True:
        raise ValueError('Not a Pure3D Weave Context source')
    if embedded_context(html_bytes.decode('utf-8-sig')) != ctx:
        raise ValueError('R10 embedded context differs from source JSON')
    if b.get('facade_source_sha256') != require_sha(scene.get('source_sha256'), 'compiled scene'):
        raise ValueError('Compiled facade source revision mismatch')
    if require_sha(ctx.get('compiled_geometry_sha256'), 'geometry') != fib.get('compiled_source_geometry_sha256'):
        raise ValueError('Fibre geometry revision mismatch')
    if require_sha(ctx.get('source_weave_sha256'), 'weave source') != fib.get('source_weave_sha256'):
        raise ValueError('Fibre weave source revision mismatch')
    if fib.get('physical_source_part') != 'Ground.terrain' or fib.get('excluded_source_part') != 'Ground.footpath':
        raise ValueError('Unexpected fibre terrain/path ownership')
    binary_path = leaf(fibre_dir, fib.get('binary'))
    raw = data(binary_path)
    if sha(raw) != require_sha(fib.get('binary_sha256'), 'root binary'):
        raise ValueError('Fibre binary SHA mismatch')
    count = fib.get('retained_roots')
    if type(count) is not int or not 1 <= count <= 250_000 or len(raw) != count * 28:
        raise ValueError('Invalid fibre root count or byte count')
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    for row in struct.iter_unpack('<7f', raw):
        if not all(math.isfinite(v) for v in row):
            raise ValueError('Fibre root data must be finite')
        if math.dist(row[:3], row[3:6]) < 1e-8:
            raise ValueError('Fibre contains a zero-length blade')
        if not 0 <= row[6] <= 1:
            raise ValueError('Fibre phase is outside [0,1]')
        for i in range(3):
            lo[i] = min(lo[i], row[i], row[i + 3])
            hi[i] = max(hi[i], row[i], row[i + 3])
    for path, snapshot in snapshots.items():
        if read_bytes(path) != snapshot:
            raise ValueError('Source changed during inspection: ' + str(path))
    return {
        'schema': 'khosan.weave-r11-inputs/1', 'status': 'INPUTS_VERIFIED_NATIVE_QA_PENDING',
        'inputs': {p.relative_to(root).as_posix(): sha(raw) for p, raw in snapshots.items()},
        'curve_html': html_path.relative_to(root).as_posix(), 'curve_sha256': sha(html_bytes),
        'baseline_html': original.relative_to(root).as_posix(), 'baseline_sha256': sha(baseline),
        'context_sha256': context_sha, 'source_weave_sha256': ctx['source_weave_sha256'],
        'compiled_geometry_sha256': ctx['compiled_geometry_sha256'],
        'fibre_binary': binary_path.relative_to(root).as_posix(), 'fibre_sha256': sha(raw),
        'fibre_roots': count, 'fibre_bounds_gl_m': {'min': lo, 'max': hi},
        'expected_sweeps': sorted(EXPECTED_SWEEPS), 'production_approved': False,
        'picture_lock_allowed': False, 'auto_publish': False,
    }


def once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError('Native renderer anchor drift: ' + old[:90])
    return text.replace(old, new, 1)


def load_source_modules(root: Path):
    """Import only the source revisions actually inspected in PR #8."""
    loaded = []
    for name, expected in MODULE_BLOBS.items():
        path = root / (name.replace('.', '/') + '.py')
        raw = read_bytes(path)
        normalized = raw.replace(b'\r\n', b'\n')
        blob = hashlib.sha1(b'blob ' + str(len(normalized)).encode() + b'\0' + normalized).hexdigest()
        if blob != expected:
            raise ValueError('Unreviewed dependency revision; reconcile before build: ' + name)
        module = importlib.import_module(name)
        if Path(module.__file__).resolve() != path.resolve():
            raise ValueError('Imported a dependency from another checkout: ' + name)
        loaded.append(module)
    return loaded


def compose_html(html: str, raw: bytes, info: dict, native, lighting) -> str:
    """Compose the two existing real shader paths on R10; preserve every other pass."""
    text = html.replace('\r\n', '\n')
    if 'const KH_FIBRE_B64=' in text:
        raise ValueError('Source already contains fibre runtime')
    runtime = (native.FIBRE_RUNTIME
        .replace('__KH_FIBRE_BASE64__', base64.b64encode(raw).decode('ascii'))
        .replace('__KH_FIBRE_COUNT__', str(info['fibre_roots']))
        .replace('__KH_FIBRE_SHA__', info['fibre_sha256']))
    text = once(text, 'let khWetFrame=0;', runtime + '\nlet khWetFrame=0;')
    anchor = 'const pPost       = compileProg(VS_FS, FS_POST);'
    text = once(text, anchor, anchor + '\n' + native.FIBRE_PROGRAM)
    text = once(text, 'pShadowInst, pRays, pPost]) {',
                'pShadowInst, pRays, pPost, pKhFibre, pKhFibreShadow]) {')
    after = '  if (maxTier >= 5 && gravelChunks > 0) {\n    gl.useProgram(pInstSolid);'
    text = once(text, after,
        '  if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass && window.__KH_FIBRE_DISABLED!==true)\n'
        '    khDrawFibres();\n' + after)
    text = once(text, 'out vec3 vKhFibreColor;\nvoid main(){',
                'out vec3 vKhFibreColor,vKhFibreWorld,vKhFibreNormal;\nvoid main(){')
    text = once(text, '  gl_Position=u_vp*vec4(pos,1.0);',
        '  vec3 tangent=normalize(aKhTip-aKhRoot);\n'
        '  vKhFibreNormal=normalize(cross(lateral,tangent)+vec3(0,.16,0));\n'
        '  vKhFibreWorld=pos;\n  gl_Position=u_vp*vec4(pos,1.0);')
    old_fragment = 'const khFibreFS=`' + native.FRAGMENT_SHADER + '`;'
    text = once(text, old_fragment, lighting.FRAG)
    anchor = 'const pKhFibre=compileProg(khFibreVS,khFibreFS);'
    text = once(text, anchor, anchor + '\n'
        'const khFibreShadowVS=khFibreVS.replace(\n'
        " 'gl_Position=u_vp*vec4(pos,1.0);','gl_Position=u_sm*vec4(pos,1.0);');\n"
        'const pKhFibreShadow=compileProg(khFibreShadowVS,FS_SHADOW);')
    bounds = info['fibre_bounds_gl_m']
    cx, cz = [(bounds['min'][i] + bounds['max'][i]) * .5 for i in (0, 2)]
    controller = once(lighting.RUNTIME, 'F.cx-7.19,F.cz-2.16', f'F.cx-({cx!r}),F.cz-({cz!r})')
    controller = once(controller, 'window.__KH_FIBRE_SHADOWS=true;',
        'window.__KH_FIBRE_SHADOWS=true;\nwindow.__KH_FIBRE_CAST=true;\nwindow.__KH_FIBRE_RECEIVE=true;')
    controller = once(controller, 'window.__KH_FIBRE_SHADOWS===false?0:',
        '(window.__KH_FIBRE_SHADOWS===false||window.__KH_FIBRE_CAST===false)?0:')
    anchor = 'let khFibreFrame=0,khFibreVAO=null,khFibreDraws=0,khFibreReady=false;'
    text = once(text, anchor, anchor + '\n' + controller)
    text = once(text, '  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,KH_FIBRE_ROOT_COUNT);',
        '  const counts=khR9Counts();khR9Visible=counts.visible;\n'
        '  gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,tSh);\n'
        "  gl.uniform1i(gl.getUniformLocation(pKhFibre,'tKhFibreSun'),0);\n"
        "  gl.uniform1i(gl.getUniformLocation(pKhFibre,'uKhShadowActive'),\n"
        '    window.__KH_FIBRE_SHADOWS!==false && window.__KH_FIBRE_RECEIVE!==false && activeRound>=6 && shadowOk?1:0);\n'
        '  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,counts.visible);')
    anchor = '    gl.disable(gl.POLYGON_OFFSET_FILL);\n    gl.bindVertexArray(null);\n  }\n\n  // PASS 2:'
    text = once(text, anchor,
        '    if(SCENE_CFG.weaveFacade && khMaterialReady && !semanticIdPass &&\n'
        '       window.__KH_FIBRE_DISABLED!==true)khR9CastShadow();\n' + anchor)
    text = once(text, 'function renderFrame() {',
        'function renderFrame() {\n  khR9Visible=0;khR9Caster=0;')
    # Integer-frame wrap, not an approximate 2*pi argument at frame 120.
    if text.count('khFibreFrame/120*6.28318530718') != 2:
        raise ValueError('Unexpected native wind clock contract')
    text = text.replace('khFibreFrame/120*6.28318530718', '(khFibreFrame%120)/120*6.28318530718')
    return text


def validate_output(root: Path, output: Path, inputs: list[Path]) -> Path:
    dest = confined(root, output)
    if dest == root.resolve() or any(p.resolve().is_relative_to(dest) for p in inputs):
        raise ValueError('Output cannot contain or replace inputs')
    if dest.exists():
        raise FileExistsError('Existing run or writer marker is never overwritten: ' + str(output))
    return dest


def write_json_exclusive(path: Path, data: dict):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def build(root: Path, curve: Path, receipt: Path, base: Path, fibres: Path, run: Path,
          *, module_loader=None) -> dict:
    # Match confined()/inspect_inputs(): Windows short names and lexical aliases
    # must use the same canonical root before producing relative receipt paths.
    root = Path(root).resolve(strict=True)
    dest = validate_output(root, run, [confined(root, p) for p in (curve, receipt, base, fibres)])
    info = inspect_inputs(root, curve, receipt, base, fibres)
    native, lighting = (module_loader or load_source_modules)(root)
    text = compose_html(read_bytes(confined(root, Path(info['curve_html']))).decode('utf-8-sig'),
                        read_bytes(confined(root, Path(info['fibre_binary']))), info, native, lighting)
    if module_loader is None:
        from pipeline.weave_surface_r11 import patch_surfaces
        from pipeline.weave_perf_r11 import patch_performance
        text = patch_performance(patch_surfaces(text))
    # Recheck every input immediately before claiming the destination. A competing
    # process can never cause silent reuse of stale receipts.
    for relative, expected in info['inputs'].items():
        if sha(read_bytes(confined(root, Path(relative)))) != expected:
            raise ValueError('Input changed during build: ' + relative)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.mkdir(exist_ok=False)  # Atomic claim; no lock deletion or stale-run retry.
    output = dest / 'facade_combined_r11.html'
    with output.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(text)
    result = dict(info, schema='khosan.weave-r11-build/1',
        status='BUILD_COMPLETED_NATIVE_QA_PENDING', builder_sha256=sha(Path(__file__).read_bytes()),
        html=output.relative_to(root).as_posix(),
        html_sha256=sha(read_bytes(output)),
        module_sources={name: sha(read_bytes(root / (name.replace('.', '/') + '.py')))
                        for name in MODULE_BLOBS} if module_loader is None else {'fixture_only': True},
        source_geometry_verified_in_browser=False, hardware_playback_verified=False,
        surface_builder_sha256=sha(read_bytes(ROOT / 'pipeline/weave_surface_r11.py')) if module_loader is None else None,
        performance_builder_sha256=sha(read_bytes(ROOT / 'pipeline/weave_perf_r11.py')) if module_loader is None else None,
        cage_and_endgrain='IMPLEMENTED_NATIVE_QA_AND_ART_REVIEW_PENDING',
        human_art_approval='NOT_REVIEWED')
    write_json_exclusive(dest / 'build_receipt.json', result)
    return result


def verify_run(root: Path, stage: Path) -> dict:
    proof = read_json(stage / 'build_receipt.json')
    if proof.get('schema') != 'khosan.weave-r11-build/1':
        raise ValueError('Unknown build receipt schema')
    modules = proof.get('module_sources', {})
    if set(modules) != set(MODULE_BLOBS):
        raise ValueError('Synthetic fixture or missing dependency receipts cannot qualify for native acceptance')
    if proof.get('builder_sha256') != sha(Path(__file__).read_bytes()):
        raise ValueError('Builder source changed since this run')
    surface = confined(root, Path('pipeline/weave_surface_r11.py'))
    if proof.get('surface_builder_sha256') != sha(read_bytes(surface)):
        raise ValueError('Surface builder changed since this run')
    performance = confined(root, Path('pipeline/weave_perf_r11.py'))
    if proof.get('performance_builder_sha256') != sha(read_bytes(performance)):
        raise ValueError('Performance builder changed since this run')
    for module, expected in modules.items():
        path = confined(root, Path(module.replace('.', '/') + '.py'))
        if sha(read_bytes(path)) != require_sha(expected, 'dependency'):
            raise ValueError('Dependency source drift since build: ' + module)
    html = confined(root, Path(proof['html']))
    if not html.is_relative_to(stage.resolve()):
        raise ValueError('Candidate escaped its immutable run directory')
    if sha(read_bytes(html)) != require_sha(proof.get('html_sha256'), 'candidate'):
        raise ValueError('Candidate HTML SHA mismatch')
    inputs = proof.get('inputs', {})
    if len(inputs) < 8:
        raise ValueError('Incomplete source receipts')
    for relative, expected in inputs.items():
        if sha(read_bytes(confined(root, Path(relative)))) != require_sha(expected, 'input'):
            raise ValueError('Input drift since build: ' + relative)
    return proof


def load_qa_report(root: Path, stage: Path, mode: str, proof: dict) -> dict | None:
    path = stage / mode / 'report.json'
    if not path.exists():
        return None
    report = read_json(path)
    if report.get('html_sha256') != proof['html_sha256']:
        raise ValueError('QA belongs to another candidate')
    probe = confined(root, Path('qa/weave_r11_probe.py'))
    if report.get('probe_source_sha256') != sha(read_bytes(probe)):
        raise ValueError('QA probe source changed; old report is not current acceptance')
    for item in report.get('artifacts', []):
        artifact = confined(root, Path(item['path']))
        if not artifact.is_relative_to((stage / mode).resolve()):
            raise ValueError('QA artifact escaped its run directory')
        if sha(read_bytes(artifact)) != require_sha(item.get('sha256'), 'QA artifact'):
            raise ValueError('QA image SHA mismatch')
    if mode == 'native-qa' and not report.get('artifacts'):
        raise ValueError('No actual images accompany native QA')
    return report


def is_hardware_renderer(renderer: Any) -> bool:
    if not isinstance(renderer, str) or not renderer.strip():
        return False
    value = renderer.lower()
    if any(word in value for word in ('swiftshader', 'llvmpipe', 'softpipe', 'software', 'warp', 'basic render')):
        return False
    return any(word in value for word in ('intel', 'nvidia', 'amd', 'radeon', 'apple', 'adreno', 'mali'))


def timing_statistics(samples: list[float]) -> dict:
    if not samples or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in samples):
        raise ValueError('Timing samples must be nonempty, finite, nonnegative milliseconds')
    ordered = sorted(samples)
    return {'samples': len(samples), 'median_ms': statistics.median(ordered),
            'p95_ms': ordered[max(0, math.ceil(.95 * len(ordered)) - 1)],
            'max_ms': max(ordered)}


def complete_views(rows: Any, expected: frozenset, labels: set) -> bool:
    if not isinstance(rows, list) or len(rows) != len(expected):
        return False
    if any(not isinstance(r, dict) or not isinstance(r.get('part'), str) for r in rows):
        return False
    if {r['part'] for r in rows} != expected:
        return False
    for row in rows:
        views = row.get('views', [])
        if row.get('technical_pass') is not True or not isinstance(views, list) or len(views) != len(labels):
            return False
        if any(not isinstance(v, dict) or not isinstance(v.get('label'), str) for v in views):
            return False
        if {v['label'] for v in views} != labels:
            return False
        if not all(v.get('technical_pass') is True and v.get('repeat_identical') is True for v in views):
            return False
    return True


def hardware_runs_valid(report: dict) -> bool:
    runs = report.get('runs', [])
    if not isinstance(runs, list) or len(runs) != 9:
        return False
    if any(not isinstance(r, dict) or type(r.get('repeat')) is not int or not isinstance(r.get('quality'), str) for r in runs):
        return False
    expected = {(i, q) for i in range(3) for q in ('full', 'low', 'adaptive')}
    if {(r['repeat'], r['quality']) for r in runs} != expected:
        return False
    try:
        for row in runs:
            if row.get('technical_pass') is not True:
                return False
            if any(type(row.get(k)) is not int or row[k] != 0 for k in
                   ('hidden_frames', 'gl_error', 'disjoint_events', 'dropped_queries', 'unexpected_extra_draws')):
                return False
            intervals, cpu, gpu = (row.get(k, []) for k in ('intervals_raw_ms', 'cpu_raw_ms', 'gpu_raw_ms'))
            if not all(isinstance(v, list) for v in (intervals, cpu, gpu)) or len(intervals) != 600 or len(cpu) != 600:
                return False
            if timing_statistics(intervals)['p95_ms'] > 1000 / 24:
                return False
            timing_statistics(cpu)
            if row.get('gpu_timer_available') is True:
                if len(gpu) < 540:
                    return False
                timing_statistics(gpu)
            elif row.get('gpu_timer_available') is not False or gpu:
                return False
    except (TypeError, ValueError, KeyError):
        return False
    return True


def closeout_status(inputs: dict, native: dict | None, hardware: dict | None,
                    *, candidate_sha: str | None = None) -> dict:
    """Conservative engineering summary. Never substitutes for owner approval."""
    n = native if isinstance(native, dict) else {}
    h = hardware if isinstance(hardware, dict) else {}
    native_bound = (candidate_sha is not None and n.get('html_sha256') == candidate_sha
                    and n.get('technical_pass') is True and n.get('js_errors') == []
                    and n.get('gl_error') == 0)
    sweeps_complete = complete_views(n.get('curve_views'), EXPECTED_SWEEPS, {'middle', 'start_cap', 'end_cap'})
    cages_complete = complete_views(n.get('cage_views'), EXPECTED_CAGES, {'front', 'back', 'top'})
    hardware_bound = (candidate_sha is not None and h.get('html_sha256') == candidate_sha
        and h.get('technical_pass') is True and is_hardware_renderer(h.get('renderer'))
        and h.get('timing_model') == 'requestAnimationFrame'
        and h.get('viewport') == [1920, 1080]
        and type(h.get('samples_per_run')) is int and h['samples_per_run'] >= 600
        and type(h.get('repeats')) is int and h['repeats'] >= 3 and hardware_runs_valid(h))
    gates = {
        'source_inputs': 'VERIFIED' if inputs.get('status') in
            ('INPUTS_VERIFIED_NATIVE_QA_PENDING', 'BUILD_COMPLETED_NATIVE_QA_PENDING') else 'BLOCKED',
        'native_geometry': 'VERIFIED' if native_bound and n.get('native_streams_identical') is True else 'BLOCKED',
        'all_four_sweeps': 'VERIFIED_SCOPED' if native_bound and sweeps_complete else 'BLOCKED',
        'cage_and_endgrain': 'VERIFIED_SCOPED' if native_bound and sweeps_complete and cages_complete
            and n.get('caps_all_views_pass') is True and n.get('cage_all_views_pass') is True else 'PENDING_VISUAL_REVIEW',
        'fibre_lighting_shadows': 'VERIFIED_SCOPED' if native_bound and n.get('fibre_all_views_pass') is True else 'BLOCKED',
        'hardware_playback': 'VERIFIED_BOUNDED' if hardware_bound else 'BLOCKED',
        'human_art_approval': 'NOT_REVIEWED',
    }
    ready = all(value.startswith('VERIFIED') for name, value in gates.items() if name != 'human_art_approval')
    return {'schema': 'khosan.weave-r11-closeout/1',
            'engineering_status': 'TECHNICAL_QA_COMPLETE_OWNER_REVIEW_REQUIRED' if ready else 'INCOMPLETE',
            'gates': gates, 'production_approved': False, 'picture_lock_allowed': False,
            'auto_publish': False, 'merge_authorized': False,
            'note': 'Source-bound technical checks do not replace independent seven-gate art and owner review.'}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('inspect', 'build', 'native-qa', 'hardware', 'gate'), default='inspect')
    prefix = 'projects/cpp_weave_style_pilot/'
    parser.add_argument('--curve', type=Path, default=Path(prefix + 'R10_NATIVE_UV_03.html'))
    parser.add_argument('--curve-receipt', type=Path, default=Path(prefix + 'R10_NATIVE_UV_03_receipt.json'))
    parser.add_argument('--base', type=Path, default=Path(prefix + 'JONI_FULL_NATIVE_DERIVATIVE_R13'))
    parser.add_argument('--fibres', type=Path, default=Path(prefix + 'R8_CPP20_FIBRE_ROOTS_V2'))
    parser.add_argument('--run', type=Path, help='New project-relative run directory (required after inspect)')
    args = parser.parse_args(argv)
    try:
        common = (ROOT, args.curve, args.curve_receipt, args.base, args.fibres)
        if args.mode == 'inspect':
            report = inspect_inputs(*common)
        else:
            if args.run is None: parser.error('--run is required')
            if args.mode == 'build': report = build(*common, args.run)
            else:
                stage = confined(ROOT, args.run)
                proof = verify_run(ROOT, stage)
                if args.mode in ('native-qa', 'hardware'):
                    from qa.weave_r11_probe import run_probe
                    report = run_probe(ROOT, stage, proof, hardware=args.mode == 'hardware')
                else:
                    native = load_qa_report(ROOT, stage, 'native-qa', proof)
                    hardware = load_qa_report(ROOT, stage, 'hardware', proof)
                    report = closeout_status(proof, native, hardware, candidate_sha=proof['html_sha256'])
        print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
        if report.get('engineering_status') == 'INCOMPLETE': return 3
        if report.get('technical_pass') is False: return 2
        return 0
    except (ValueError, FileNotFoundError, FileExistsError, ImportError) as exc:
        print(json.dumps({'status': 'BLOCKED', 'error': str(exc), 'production_approved': False}, ensure_ascii=True))
        return 2


if __name__ == '__main__':
    sys.exit(main())
