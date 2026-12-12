"""Build an opt-in 10-second experiment from an untouched, generated native facade."""
from __future__ import annotations
import argparse,hashlib,json,re,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()
def once(text,old,new):
    if text.count(old)!=1:raise ValueError(f'Source anchor drift: {old[:90]}')
    return text.replace(old,new,1)
def shader(text,name):
    m=re.search(r'const '+re.escape(name)+r' = GL_COMMON \+ `(.*?)`;',text,re.S)
    if not m:raise ValueError(f'Missing {name}')
    return m.group(1)

def instrument(text,variant,source_sha):
    clock=(HERE/'clock.mjs').read_text().replace('export ','')
    config=json.dumps({'variant':variant,'source_sha256':source_sha,'frames':240,'fps':24})
    text=once(text,"'use strict';","'use strict';\n"+clock+'\nconst AN_CONFIG='+config+';\nlet anDebugMode=0;\n')
    text=once(text,'function walkTick(now) {','function walkTick(now) {\n  return; // capture is exclusively absolute-frame controlled\n')
    # Interaction cannot race capture. Original file is untouched for normal exploration.
    text=once(text,"const URLP = new URLSearchParams(location.search);","const URLP = new URLSearchParams(location.search);\nURLP.set('clean','1');")
    if variant=='anime':
        fs=shader(text,'FS_SOLID');surface=(HERE/'surface.glsl').read_text()
        if '`' in surface or '${' in surface:raise ValueError('Unsafe GLSL template')
        fs2=once(fs,'  float fl_ = gl_FrontFacing ? 1.0 : -1.0;',surface+'\n  float fl_ = gl_FrontFacing ? 1.0 : -1.0;')
        text=once(text,fs,fs2)
        post=shader(text,'FS_POST');ink=(HERE/'ink.glsl').read_text()
        post2=once(post,'void main() {',ink+'''\nvoid main() {
  ivec2 ap=ivec2(gl_FragCoord.xy);
  if(anDebug>0){
    if(anDebug==1)fragColor=vec4(texelFetch(anNormals,ap,0).rgb,1.0);
    else if(anDebug==2)fragColor=vec4(texelFetch(anObjects,ap,0).rgb,1.0);
    else fragColor=vec4(texelFetch(anParts,ap,0).rgb,1.0);
    return;
  }
''')
        post2=once(post2,'vec3 cSharp = max(c0 + (c0 - cNbr) * 0.22, vec3(0.0));','vec3 cSharp = c0; // no micro-sharpening on painted surfaces')
        post2=once(post2,'  c = tmap(c);','  c = tmap(c);\n  c = mix(c,vec3(0.035,0.026,0.05),anInkAt(px)*0.72);')
        text=once(text,post,post2)
        anchor='  // PASS 5: Final ACES Filmic + Film Grade + IGN Dithering Composite'
        text=once(text,anchor,'  anDrawData();\n'+anchor)
        text=once(text,'  gl.useProgram(pPost); gl.bindVertexArray(vaoFS);','  gl.useProgram(pPost); gl.bindVertexArray(vaoFS);\n  anBindPost();')
    api=(HERE/'runtime.js').read_text()
    init='rebuildSceneGeometry(DIMS);\nresizeTargets();\nrenderFrame();\nwindow.__SCENE_READY__'
    text=once(text,init,api+'\nrebuildSceneGeometry(DIMS);\nresizeTargets();\nrenderFrame();\nwindow.__SCENE_READY__')
    # Disable user input during this export, without patching the production source.
    text=once(text,'let lastTick = performance.now();',"for(const ev of ['keydown','keyup','pointerdown','pointermove','pointerup'])window.addEventListener(ev,e=>e.stopImmediatePropagation(),true);\nlet lastTick = performance.now();")
    return text

def prepare(scene,out):
    scene=Path(scene);out=Path(out)
    if out.exists():raise FileExistsError('Use a new bundle directory')
    if not scene.is_file() or scene.is_symlink():raise ValueError('Regular built scene required')
    raw=scene.read_bytes();text=raw.decode('utf-8')
    if '__SCENE_JSON__' in text or 'const AN_CONFIG' in text:raise ValueError('Unexpanded/already instrumented scene')
    start=text.index('const SCENE_CFG = ')+len('const SCENE_CFG = ')
    cfg,_=json.JSONDecoder().raw_decode(text[start:])
    parts=cfg.get('weaveFacade',{}).get('parts',[])
    if not parts:raise ValueError('Static Weave facade required')
    digest=sha(raw)
    outputs={'original.html':raw}
    for mode in ['baseline','anime']:outputs[mode+'.html']=instrument(text,mode,digest).encode()
    manifest={'schema':'khosan.anime10-bundle/1','source_sha256':digest,
      'geometry_contract_sha256':sha(json.dumps(parts,sort_keys=True,separators=(',',':')).encode()),
      'scene_source_sha256':cfg['weaveFacade']['source_sha256'],'parts':len(parts),
      'frames':240,'fps':24,'duration_s':10,'output':[720,1280],
      'production_ready':False,'native_oriverse_verified':False,
      'files':{n:sha(b) for n,b in outputs.items()}}
    out.mkdir(parents=True)
    try:
        for name,data in outputs.items():(out/name).write_bytes(data)
        (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    except Exception:shutil.rmtree(out);raise
    return manifest
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--scene',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(json.dumps(prepare(a.scene,a.out),indent=2))
