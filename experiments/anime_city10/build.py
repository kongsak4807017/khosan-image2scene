#!/usr/bin/env python3
"""Build the CITY10 experiment through Image2Scene's actual emitter and renderer.
No generated image, sprite sheet, video overlay or alternate 3D engine is used.
Only the emitted experiment HTML is patched; production source stays unchanged.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
BASE='24056760315c87ee69828550ca5e9d95137caad1'
TEMPLATE_BLOB='1ea08e947dde67a2668f7a721d52480a20833eeb'

def replace_once(text,old,new):
    if text.count(old)!=1: raise ValueError(f'Expected exactly one source anchor: {old[:90]!r}')
    return text.replace(old,new,1)

def build_config():
    return {'schema':'khosan.city10/1','fps':24,'duration_frames':240,
      'source_type':'procedural_geometry','uses_generated_images':False,
      'profile':'cel_only_v0','full_anime_v1':False,'reference_video_id':'o6wtDPVkKqI',
      'reference_source_sha256':'1540ee85c2fc03b0757ede6286b4bc50bd0e4d2331907930eb54ed724c52d073',
      'reference_usage':'visual direction only; no source pixels loaded into renderer',
      'engine_paths':['pipeline/map_scene_builder.py','pipeline/_map_scene_webgl2_template.html'],
      'shots':[{'id':'s01','start':0,'end':72},{'id':'s02','start':72,'end':168},{'id':'s03','start':168,'end':240}],
      'scope':'static articulated mechanical sculpture, camera movement, cel lighting; no combat/rig validation',
      'native_oriverse_verified':False,'production_ready':False}

def authoring_inputs():
    cams=[{'name':'Skyline','eye':[22,6,68],'target':[0,17,0],'fov':43},
          {'name':'WirePass','eye':[11,5,35],'target':[0,23,0],'fov':55},
          {'name':'Armor','eye':[10,27,16],'target':[0,27,1],'fov':42}]
    layout={'scene_name':'KHOSAN_CITY10','is_outdoor':True,'has_mountains':False,
            'world_size_m':[100,100],'zones':[],'cameras':cams,'actor_markers':[]}
    # Linear artist-authored palette; not a measured reconstruction of source colors.
    colors={0:[.025,.020,.032],1:[.19,.12,.14],2:[.07,.055,.09],3:[.06,.10,.14],
        5:[.12,.065,.035],6:[.08,.07,.10],7:[.21,.07,.39],8:[.40,.46,.55],
        9:[1,.48,.08],10:[.018,.023,.036],12:[.095,.085,.11],
        15:[.36,.76,.035],16:[.17,.035,.055],17:[.10,.12,.19],18:[.4,.14,.24],
        19:[.07,.09,.14],20:[.024,.045,.029]}
    calib={'skyTop':[.13,.045,.075],'skyHor':[1,.26,.05], 'sunDir':[-.45,.3,-.85],
       'sunInt':1.2,'initPoseExp':1,'fogDens':.0018,
       'textures':[{'name':f'Material_{i}','mat_id':i,'albedo_linear':c,'roughness':.85,'metallic':0} for i,c in colors.items()],
       'film_grade':{'exposure':1.12,'saturation':1.10,'fog_density':.0018,
         'fog_color_linear':[.45,.12,.09],'bloom_strength':.04,'grain_strength':0,'vignette_strength':.10}}
    return layout,calib

CEL='''
  if (u_cityAnime > 0.5) {
    vec3 base = u_palette[idx];
    float lit = dot(normalize(n0), normalize(vec3(-0.65,0.65,0.55)));
    float band = smoothstep(0.20,0.24,lit);
    float shadowBand = smoothstep(0.35,0.55,sh);
    vec3 shade = mix(vec3(0.28,0.23,0.43),vec3(1.12,0.90,0.71),band);
    c = base * shade * mix(0.72,1.0,shadowBand);
    float rim = pow(1.0-max(dot(normalize(n0),V),0.0),4.0);
    c += base * rim * 0.28;
    if (v_mat == 9 || v_mat == 15) c += base * 0.45;
  }
'''

def build(out):
    tpl=ROOT/'pipeline/_map_scene_webgl2_template.html'
    raw=tpl.read_bytes()
    blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    if blob!=TEMPLATE_BLOB: raise ValueError('Engine template changed; inspect and rebase anchors before building')
    if out.exists(): raise FileExistsError('Use a new run directory to avoid mixing evidence')
    out.mkdir(parents=True)
    sys.path.insert(0,str(ROOT))
    from pipeline.map_scene_builder import emit_standalone_webgl2_html
    layout,calib=authoring_inputs()
    page=out/'city10.html'
    emit_standalone_webgl2_html(layout,calib,page)
    html=page.read_text(encoding='utf8')
    html=replace_once(html,'function rebuildSceneGeometry(dims) {',
        'function rebuildSceneGeometry(dims) {\n  if (SCENE_CFG.name === "KHOSAN_CITY10") return rebuildCity10(dims);')
    runtime=(HERE/'city.js').read_text(encoding='utf8')
    html=replace_once(html,'function rebuildSceneGeometry(dims) {',runtime+'\nfunction rebuildSceneGeometry(dims) {')
    start=html.index('const FS_SOLID =');end=html.index('`;\n',start)+2
    shader=html[start:end]
    shader=replace_once(shader,'`\n','`\nuniform float u_cityAnime;\n')
    shader=replace_once(shader,'  float fogRate = (v_mat == 19) ? 0.78 : 0.65;',
                       CEL+'\n  float fogRate = (v_mat == 19) ? 0.78 : 0.65;')
    html=html[:start]+shader+html[end:]
    html=replace_once(html,"  gl.uniform1fv(gl.getUniformLocation(prog, 'u_metal'), metalArr);",
       "  gl.uniform1fv(gl.getUniformLocation(prog, 'u_metal'), metalArr);\n  gl.uniform1f(gl.getUniformLocation(prog, 'u_cityAnime'), cityAnimeEnabled ? 1 : 0);")
    # Camera film mode has no real-time updates. Manual UI is hidden in capture.
    html=replace_once(html,'function walkTick(now) {','function walkTick(now) {\n  if (URLP.get("capture") === "1") return;')
    html=replace_once(html,'window.__SCENE_READY__ = true;',
          'window.__SCENE_READY__ = true;\nwindow.KHOSAN_CITY10.seekFrame(0);')
    page.write_text(html,encoding='utf8')
    js=html.split('<script type="module">',1)[1].split('</script>',1)[0]
    jsfile=out/'generated_scene.mjs';jsfile.write_text(js,encoding='utf8')
    subprocess.run(['node','--check',str(jsfile)],check=True)
    cfg=build_config()
    cfg.update({'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        'base_commit':BASE,'engine_template_git_blob':blob,
        'emitter_sha256':hashlib.sha256((ROOT/'pipeline/map_scene_builder.py').read_bytes()).hexdigest(),
        'html_sha256':hashlib.sha256(page.read_bytes()).hexdigest(),
        'scene_code_sha256':hashlib.sha256((HERE/'city.js').read_bytes()).hexdigest()})
    (out/'build_receipt.json').write_text(json.dumps(cfg,indent=2),encoding='utf8')
    return cfg

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();print(json.dumps(build(args.output.resolve()),indent=2))
