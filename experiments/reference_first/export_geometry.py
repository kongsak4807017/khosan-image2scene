"""Execute the repository's mesh builder in Node; export genuine 3D buffers for offline review."""
from pathlib import Path
import subprocess,json,hashlib
from build_reference_first import template_path,scene_spec
HERE=Path(__file__).resolve().parent
text=template_path().read_text()
maths=text[text.index('const { abs,'):text.index('__CALIB_BLOCK__')]
mesh=text[text.index('function surfaceNets('):text.index('// 2. GLSL')]
pre="""const fs=require('node:fs');const sceneSeed=20261128;
const SCENE_CFG={is_outdoor:true};const DIMS={};
let COLLIDERS=[],surfaceNetCount=0,gravelChunks=0,foliageBlades=0,leafInstanceCount=0;
function uploadSolidGeometry(){} function rebuildVolumetricSkylight(){} function updateManifestStats(){}
"""
tail="""
rebuildWeaveGeometry();
fs.writeFileSync('output/vertices.bin',Buffer.from(weaveVertices.buffer));
fs.writeFileSync('output/indices.bin',Buffer.from(weaveIndices.buffer));
fs.writeFileSync('output/groups.json',JSON.stringify(weaveDraws,null,2));
console.log(JSON.stringify({vertices:weaveVertices.length/14,triangles:weaveIndices.length/3,groups:weaveDraws.length}));
"""
code=pre+maths+mesh+'\nconst RF_SPEC='+json.dumps(scene_spec())+';\n'+(HERE/'geometry_runtime.js').read_text()+tail
(HERE/'output'/'mesh_export.cjs').write_text(code)
subprocess.run(['node','output/mesh_export.cjs'],cwd=HERE,check=True)
receipt={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [HERE/'output'/'vertices.bin',HERE/'output'/'indices.bin',HERE/'geometry_runtime.js',template_path()]}
(HERE/'qa'/'geometry_export.json').write_text(json.dumps(receipt,indent=2))
