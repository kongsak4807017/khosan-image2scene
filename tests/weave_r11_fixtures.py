"""Extract only SHA-pinned shader constants, without importing build dependencies.

The HTML below is a synthetic assembly fixture, NOT the R10/Joni renderer.
"""
import ast
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
from pipeline.weave_r11_resume import MODULE_BLOBS


def constants():
    folder=Path(os.environ.get('KHOSAN_R11_SOURCE_DIR',str(Path(__file__).resolve().parents[1]/'pipeline')))
    outputs=[]
    selected=[{'VERTEX_SHADER','FRAGMENT_SHADER','FIBRE_PROGRAM','FIBRE_RUNTIME'}, {'FRAG','RUNTIME'}]
    for (name,expected),names in zip(MODULE_BLOBS.items(),selected):
        path=folder/(name.rsplit('.',1)[-1]+'.py')
        raw=path.read_bytes().replace(b'\r\n',b'\n')
        actual=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if actual!=expected:raise ValueError('Unreviewed shader source '+str(path))
        tree=ast.parse(raw)
        assignments=[n for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1
                     and isinstance(n.targets[0],ast.Name) and n.targets[0].id in names]
        if len(assignments)!=len(names):raise ValueError('Missing reviewed shader constants')
        scope={'__builtins__':{},'chr':chr}
        # These are exact hash-pinned literal assignments only: no imports,
        # build functions, file/network operations, or untrusted expressions.
        exec(compile(ast.Module(body=assignments,type_ignores=[]),str(path),'exec'),scope)
        outputs.append(SimpleNamespace(**{name:scope[name] for name in names}))
    return outputs


def source_fixture():
    return '''// SYNTHETIC ASSEMBLY FIXTURE -- not an owner scene
const R10_UV_SENTINEL="layout(location=7) in vec2 aKhCurveUV;";
let khWetFrame=0;
const pPost       = compileProg(VS_FS, FS_POST);
for(const p of [pShadowInst, pRays, pPost]) {
  bindUniforms(p);
}
function renderFrame() {
  if(activeRound>=6){
    gl.disable(gl.POLYGON_OFFSET_FILL);
    gl.bindVertexArray(null);
  }

  // PASS 2:
  if (maxTier >= 5 && gravelChunks > 0) {
    gl.useProgram(pInstSolid);
  }
}
'''
