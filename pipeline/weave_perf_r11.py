"""Derivative-only WebGL submission optimization; shader and draw order unchanged.

Cache uniform locations by WebGLProgram identity. Replace synchronous error
polling after each of the 107 material draws with a bounded end-of-batch drain.
Per-draw diagnostic mode remains available. Every error still fails native QA.
"""
from __future__ import annotations

PATCHES=[
    ("    const err=gl.getError();\n    if(err)khDrawGLErrors.push({part:pending.first,error:err});",
     "    const err=window.__KH_PER_DRAW_GL_DEBUG===true?gl.getError():0;\n    if(err)khDrawGLErrors.push({part:pending.first,error:err});"),
    ("      const err=gl.getError();\n      if(err)khDrawGLErrors.push({part:item.id,error:err});",
     "      const err=window.__KH_PER_DRAW_GL_DEBUG===true?gl.getError():0;\n      if(err)khDrawGLErrors.push({part:item.id,error:err});"),
    ("  khAppliedCount=applied;\n  khDrawCalls=calls;",
     """  for(let khPoll=0;khPoll<16;khPoll++){
    const khFrameGLError=gl.getError();
    if(!khFrameGLError)break;
    khDrawGLErrors.push({part:'FRAME_BATCH',error:khFrameGLError});
  }
  khAppliedCount=applied;
  khDrawCalls=calls;"""),
]

CACHE=r"""
// R11 cached locations; compiled programs are never relinked in this renderer.
function khUniformLocation(program,name){
  const cache=khUniformLocation.cache||(khUniformLocation.cache=new WeakMap());
  let locations=cache.get(program);
  if(!locations){locations=new Map();cache.set(program,locations);}
  if(!locations.has(name))locations.set(name,gl.getUniformLocation(program,name));
  return locations.get(name);
}
window.__KH_PER_DRAW_GL_DEBUG=false;
"""

def patch_performance(html: str) -> str:
    if 'function khUniformLocation(' in html:
        raise ValueError('R11 submission optimization already applied')
    for old,new in PATCHES:
        if html.count(old)!=1:
            raise ValueError('R11 material submission anchor drift: '+old[:90])
        html=html.replace(old,new,1)
    html=html.replace('gl.getUniformLocation(', 'khUniformLocation(')
    # The cache body is inserted after replacement, so its miss path calls GL.
    anchor='function khDrawBoundWeave(){'
    if anchor not in html:
        raise ValueError('Missing native material draw function')
    if html.count(anchor)!=1:
        raise ValueError('Ambiguous native material draw function')
    return html.replace(anchor,CACHE+'\n'+anchor,1)
