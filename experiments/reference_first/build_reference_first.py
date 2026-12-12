"""Build a reference-locked geometry/camera study using the existing KHOSAN renderer.
No anime shader is added. Source frames are review evidence, never scene textures.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
SOURCE_ID='1LNxNalcsMtiOS7G_1ZYR9y5LOPXOXqrQ'
SOURCE_SHA='1540ee85c2fc03b0757ede6286b4bc50bd0e4d2331907930eb54ed724c52d073'
EYE=[0.0,1.4,10.0];PITCH=math.radians(15);FOV=44.0;ASPECT=16/9

def template_path():return REPO/'pipeline/_map_scene_webgl2_template.html'
def unproject(u,v,depth):
    if not all(math.isfinite(x) for x in (u,v,depth)) or depth<=0:raise ValueError('finite positive view depth required')
    th=math.tan(math.radians(FOV)/2); x=(2*u-1)*th*ASPECT*depth;y=(1-2*v)*th*depth
    return [EYE[0]+x,EYE[1]+y*math.cos(PITCH)+depth*math.sin(PITCH),EYE[2]+y*math.sin(PITCH)-depth*math.cos(PITCH)]
def project(p):
    x,y,z=[a-b for a,b in zip(p,EYE)];d=y*math.sin(PITCH)-z*math.cos(PITCH);q=y*math.cos(PITCH)+z*math.sin(PITCH)
    if d<=0:raise ValueError('point behind camera')
    th=math.tan(math.radians(FOV)/2);return [.5+x/(2*th*ASPECT*d),.5-q/(2*th*d)]
def shader_sources(text):
    return {m.group(1):m.group(2) for m in re.finditer(r'const ((?:FS_|VS_)[A-Z_]+)\s*=\s*(?:GL_COMMON\s*\+\s*)?`([\s\S]*?)`;',text)}
def scene_spec():
    return dict(schema='khosan.reference-first/1',phase='GEOMETRY_CAMERA_BLOCKOUT',
      source_id=SOURCE_ID,source_sha256=SOURCE_SHA,reference_anchor_s=120.0,
      reference_image_size=[1280,720],reference_frame_aspect='16:9',duration_s=10,fps=24,
      anime_shader_enabled=False,production_ready=False,artist_approved=False,
      motion_provenance='AUTHORED_PARALLAX_TEST_NOT_SOURCE_CAMERA_RECOVERY',
      camera=dict(eye=EYE,pitch_deg=15,fov_deg=FOV,aspect=ASPECT,units='m',up='+Y',
        provenance='MANUAL_SCREEN_SPACE_CALIBRATION; metric scale and hidden geometry are inferred'),
      projection_landmarks=[
        dict(id='left_frame_inner_edge',uv=[.344,.5],depth=5.8),
        dict(id='suspended_box_bottom_right',uv=[.609,.32],depth=7.0),
        dict(id='truck_mirror_center',uv=[.677,.393],depth=7.6),
        dict(id='figure_head_center',uv=[.481,.771],depth=6.5),
        dict(id='distant_tower_top',uv=[.671,.08],depth=65.0)],
      observed=['tall cylindrical assembly left','suspended rectangular housing above opening',
        'large truck and covered cargo right','small central human silhouette with shoulder bag',
        'cropped car lower left','distant towers and tree layer'],
      inferred=['all metric depths and backside geometry','material-neutral clay values',
        '10-second lateral camera motion','simplified anonymous mannequin; no facial reconstruction'])

def build_html():
    sys.path.insert(0,str(REPO))
    from pipeline.map_scene_builder import emit_standalone_webgl2_html
    out=HERE/'output';out.mkdir(exist_ok=True)
    cfg=scene_spec(); target=[0,EYE[1]+math.sin(PITCH)*10,EYE[2]-math.cos(PITCH)*10]
    layout=dict(scene_name='RF-01 Industrial corridor — geometry / camera only',is_outdoor=True,world_size_m=[120,160],zones=[],cameras=[dict(name='Source composition at 120.00s',eye=EYE,target=target,fov=FOV)],film_grade=dict(exposure=1.0,saturation=0.0,bloom_strength=0.0,grain_strength=0.0,vignette_strength=0.0,fog_density=0.0))
    textures=[dict(name='clay_dark',mat_id=21,albedo_linear=[.055]*3,roughness=1.0,metallic=0),dict(name='clay_mid',mat_id=22,albedo_linear=[.25]*3,roughness=1.0,metallic=0),dict(name='clay_light',mat_id=23,albedo_linear=[.61]*3,roughness=1.0,metallic=0)]
    calib=dict(skyTop=[.58]*3,skyHor=[.73]*3,sunDir=[-.4,.7,.5],sunInt=.7,fogDens=0,textures=textures,initPoseExp=1,film_grade=layout['film_grade'])
    temp=out/'_base.html';emit_standalone_webgl2_html(layout,calib,temp,weave_facade=dict(parts=[],seed=20261128,source_sha256=SOURCE_SHA))
    html=temp.read_text();runtime=(HERE/'geometry_runtime.js').read_text();old=(REPO/'movie2scene/_weave_facade_renderer.js').read_text()
    if html.count(old)!=1:raise RuntimeError('facade runtime insertion anchor changed')
    html=html.replace(old,'const RF_SPEC='+json.dumps(cfg,separators=(',',':'))+';\n'+runtime)
    # Geometry study: existing shaders are byte-identical. Only scaffold/film controls change.
    html=html.replace("let activeRound = Math.max(1, Math.min(8, parseInt(URLP.get('round') || '8', 10) || 8));","let activeRound = 5;")
    html=re.sub(r'  const fogDens = activeRound[^\n]+', '  const fogDens = 0.0;',html)
    marker='requestAnimationFrame(walkTick);\n</script>'
    if html.count(marker)!=1:raise RuntimeError('final adapter anchor changed')
    html=html.replace(marker,(HERE/'camera_adapter.js').read_text()+'\n</script>')
    if shader_sources(html)!=shader_sources(template_path().read_text()):raise RuntimeError('Shader changes forbidden in geometry gate')
    temp.unlink();return html

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path);a=p.parse_args()
    if a.source and hashlib.sha256(a.source.read_bytes()).hexdigest()!=SOURCE_SHA:raise SystemExit('SOURCE_HASH_MISMATCH')
    html=build_html();o=HERE/'output'/'reference_first.html';o.write_text(html,encoding='utf-8')
    spec=scene_spec();(HERE/'reference_scene.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2))
    receipt=dict(html_sha256=hashlib.sha256(o.read_bytes()).hexdigest(),template_sha256=hashlib.sha256(template_path().read_bytes()).hexdigest(),shader_blocks_unchanged=len(shader_sources(html)),source_sha256=SOURCE_SHA,source_validated=bool(a.source),phase=spec['phase'],anime_shader_enabled=False)
    (HERE/'qa'/'build.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
