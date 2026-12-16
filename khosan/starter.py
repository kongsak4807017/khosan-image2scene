"""Self-contained authored training lodge, using existing R10/R11 renderer modules.

This is NOT Joni and NOT compiled-C++ parity. Maps/roots use the named Python
reference backend so a first build needs neither owner media nor a compiler.
"""
from __future__ import annotations
import random
import struct
import platform
from pathlib import Path
from .core import ROOT, confined, digest, git_revision, installed_versions, new_run, read_json, write_json

PLAN = 'movie2scene/examples/training_lodge.object-plan.json'
SOURCE_FILES = [PLAN, 'khosan/starter.py', 'khosan/core.py',
    'pipeline/weave_native_material_derivative.py','pipeline/weave_curve_uv_r9.py',
    'pipeline/weave_surface_r11.py','pipeline/weave_perf_r11.py',
    'pipeline/weave_r11_resume.py','pipeline/weave_native_fibre_derivative.py',
    'pipeline/weave_fibre_lighting_r9.py','runtime/weave/curved_uv_r9.js',
    'pipeline/_map_scene_webgl2_template.html','pipeline/map_scene_builder.py',
    'movie2scene/weave_facade.py','movie2scene/weave_facade_geometry.py',
    'movie2scene/_weave_facade_renderer.js','movie2scene/weave_context_v2.py',
    'pipeline/weave_texture_baker.py','pipeline/weave_texture_intelligence.py',
    'pipeline/cpp_style_intelligence.py','requirements-agentkit.lock',
    'pipeline/material_rag.py','pipeline/material_ir.py','pipeline/openmvs_oracle.py',
    'pipeline/perceptual_metrics.py','rag_library/multimodal_rag_index.json',
    '.agents/skills/art-director-harness/references/LEARNED_PATTERNS_LEDGER.json',
    'research/curated_cpp_styles/recipes/419.json',
    'research/curated_cpp_styles/recipes/503.json',
    'research/curated_cpp_styles/recipes/627.json',
    'research/cpp-3d-styles/skills/code-to-video-cpp/library/recipes/419.json',
    'research/cpp-3d-styles/skills/code-to-video-cpp/library/recipes/503.json',
    'research/cpp-3d-styles/skills/code-to-video-cpp/library/recipes/627.json']


def reference_roots(compiled: dict, count: int = 4096, seed: int = 419) -> tuple[bytes, dict]:
    """Uniform samples on the ACTUAL flat terrain top; exclude actual path bounds."""
    if type(count) is not int or not 400 <= count <= 20000:
        raise ValueError('Reference root count must be 400..20000')
    parts = {p['id']:p for p in compiled['parts']}
    ground, path = parts['Ground.terrain'], parts['Ground.footpath']
    for part in (ground,path):
        if part['shape']['type'] != 'box' or part['shape'].get('pitch',0) != 0:
            raise ValueError('Starter root sampler only accepts these authored horizontal source boxes')
    def center(part):
        xyz = [a+b for a,b in zip(part['origin'],part['shape']['center'])]
        return [xyz[0]*.01, xyz[2]*.01, -xyz[1]*.01]
    g, p = center(ground), center(path)
    gs, ps = ground['shape']['size'], path['shape']['size']
    top = g[1]+gs[2]*.005
    # Keep root patches inside the flat top, away from beveled terrain borders.
    lo = [max(g[0]-gs[0]*.005+.2,p[0]-3.6), top, max(g[2]-gs[1]*.005+.2,p[2]-3.3)]
    hi = [min(g[0]+gs[0]*.005-.2,p[0]+3.6), top+.11, min(g[2]+gs[1]*.005-.2,p[2]+3.3)]
    if lo[0] >= hi[0] or lo[2] >= hi[2]:
        raise ValueError('Invalid source patch extent')
    rng, data, kept = random.Random(seed), bytearray(), 0
    for _ in range(count*30):
        x,z = rng.uniform(lo[0],hi[0]),rng.uniform(lo[2],hi[2])
        if abs(x-p[0]) < ps[0]*.005+.03 and abs(z-p[2]) < ps[1]*.005+.03:
            continue
        phase, height = rng.random(), rng.uniform(.055,.105)
        data.extend(struct.pack('<7f',x,top,z,x,top+height,z,phase))
        kept += 1
        if kept == count:
            break
    if kept != count:
        raise ValueError('Bounded sampler could not fill root patch')
    raw = bytes(data)
    return raw, {'fibre_roots':kept,'fibre_sha256':digest(raw),
                 'fibre_bounds_gl_m':{'min':lo,'max':hi}, 'seed':seed,
                 'producer':'PYTHON_REFERENCE_FLAT_SOURCE_SAMPLER_NOT_CPP20',
                 'source_part':'Ground.terrain','excluded_part':'Ground.footpath'}


def build(run: str, root: Path = ROOT) -> dict:
    # Imports are intentionally lazy: doctor works before dependencies are installed.
    from movie2scene.weave_facade import load_object_plan, compile_facade
    from movie2scene.weave_context_v2 import build_context
    from pipeline.weave_texture_baker import bake
    from pipeline.weave_texture_intelligence import propose
    from pipeline.weave_native_material_derivative import create_derivative
    from pipeline.weave_curve_uv_r9 import build_patch
    from pipeline.weave_r11_resume import compose_html, load_source_modules
    from pipeline.weave_surface_r11 import patch_surfaces
    from pipeline.weave_perf_r11 import patch_performance
    if Path.cwd().resolve() != root.resolve():
        raise ValueError('Run the starter from this checkout root; legacy RAG paths are relative')
    environment = {'python':platform.python_version(),'system':platform.system(),
                   'machine':platform.machine(),'dependencies':installed_versions(root)}
    source = load_object_plan(confined(root,PLAN))
    if source['references']:
        raise ValueError('Portable authored starter must not depend on reference photographs')
    compiled = compile_facade(source)
    snapshots = {p:digest(confined(root,p).read_bytes().replace(b'\r\n',b'\n')) for p in SOURCE_FILES}
    stage = new_run(root,run)
    try:
        wood,wet = stage/'wood',stage/'wet'
        bake('wood',wood,size=128,seed=627,span_m=.85)
        bake('wet_stone',wet,size=128,seed=503,span_m=1.2)
        bindings = {}
        for kind,folder in (('wood',wood),('wet_stone',wet)):
            plan = propose(source,texture_folder=folder.relative_to(root).as_posix(),kind=kind,
                           project_root=root,include_nonbox=True)
            bindings.update(plan['bindings'])
        context = build_context(source,bindings,project_root=root)
        context_path = stage/'context.json'
        write_json(context_path,context)
        base = stage/'base'
        create_derivative(base,context_file=context_path,allow_nonbox=True,object_plan=confined(root,PLAN))
        curve = stage/'curve.html'
        build_patch(base/'facade_local_pbr.html',context_path,curve,receipt_file=stage/'curve_receipt.json')
        raw,roots = reference_roots(compiled)
        (stage/'roots.bin').write_bytes(raw)
        write_json(stage/'roots_receipt.json',roots)
        native,lighting = load_source_modules(root)
        html = compose_html(curve.read_text(encoding='utf8'),raw,roots,native,lighting)
        html = patch_performance(patch_surfaces(html))
        # The shader module is reused, but training provenance is never labelled C++.
        html = html.replace('cpp_source_sha256:KH_FIBRE_SHA','reference_root_sha256:KH_FIBRE_SHA')
        html = html.replace('C++20','Python-reference').replace('CPP20','PYTHON_REFERENCE')
        banner = "\nwindow.__KH_STARTER__={training_only:true,owner_scene:false,production_approved:false,backend:'PYTHON_REFERENCE'};\n"
        if html.count('</script>') != 1:
            raise ValueError('Unexpected native module script count')
        html = html.replace('</script>',banner+'</script>',1)
        (stage/'facade.html').write_text(html,encoding='utf8',newline='\n')
        for p,expected in snapshots.items():
            if digest(confined(root,p).read_bytes().replace(b'\r\n',b'\n')) != expected:
                raise ValueError('Source changed during build: '+p)
        artifacts = {p.relative_to(stage).as_posix():digest(p.read_bytes())
                     for p in stage.rglob('*') if p.is_file()}
        report = {'schema':'khosan.starter-build/1','status':'BUILT_NOT_YET_RENDER_VERIFIED',
            'revision':git_revision(root),'environment':environment,
            'scene':'training-lodge','source_plan':PLAN,
            'source_parts':len(compiled['parts']),'source_hashes_lf':snapshots,'artifacts':artifacts,
            'html':'facade.html','html_sha256':digest((stage/'facade.html').read_bytes()),
            'baseline':'base/facade_local_pbr.html','material_parts':len(bindings),
            'root_count':roots['fibre_roots'],'backend':'PYTHON_REFERENCE_NOT_CPP20',
            'source_reference_photos':0,'owner_scene':False,'production_approved':False,
            'hardware_performance_verified':False,'human_art_approval':'NOT_REVIEWED'}
        write_json(stage/'starter_receipt.json',report)
        return report
    except Exception as exc:
        write_json(stage/'failure.json',{'status':'FAILED_PRESERVED_RUN','error':str(exc),'production_approved':False})
        raise


def verify_inputs(stage: Path, root: Path = ROOT) -> dict:
    proof = read_json(stage/'starter_receipt.json')
    if proof.get('schema') != 'khosan.starter-build/1' or proof.get('owner_scene') is not False:
        raise ValueError('Not a portable training receipt')
    if set(proof.get('source_hashes_lf',{})) != set(SOURCE_FILES):
        raise ValueError('Incomplete starter source receipt')
    for name,expected in proof['source_hashes_lf'].items():
        if digest(confined(root,name).read_bytes().replace(b'\r\n',b'\n')) != expected:
            raise ValueError('Source drift since build: '+name)
    if not proof.get('artifacts'):
        raise ValueError('Missing starter artifacts')
    for name,expected in proof['artifacts'].items():
        file = confined(stage,name)
        if not file.is_file() or digest(file.read_bytes()) != expected:
            raise ValueError('Artifact missing or changed: '+name)
    if proof.get('html') != 'facade.html' or digest((stage/'facade.html').read_bytes()) != proof.get('html_sha256'):
        raise ValueError('Candidate HTML changed')
    return proof
