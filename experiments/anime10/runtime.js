// Executed within the existing native module after all engine resources exist.
// This adapter deliberately accepts STATIC facade geometry only.
const anBound=validateParts(SCENE_CFG.weaveFacade.parts);
const anByPart=new Map(anBound.map(p=>[p.id,p]));
let anTargets=null,anBusy=false,anIdentity=null,anDisposed=false;
const anDataFS=GL_COMMON+`
precision highp int;
in vec3 v_wn;
flat in int v_mat;
uniform highp uint anObjectId,anPartId;
uniform int anRole;
layout(location=0) out vec4 normalMask;
layout(location=1) out vec4 objectRole;
layout(location=2) out vec4 partMaterial;
vec3 bytes24(uint id){return vec3(float((id>>16u)&255u),float((id>>8u)&255u),float(id&255u))/255.0;}
void main(){
 vec3 N=normalize(v_wn)*(gl_FrontFacing?1.0:-1.0);
 normalMask=vec4(N*0.5+0.5,1.0);
 objectRole=vec4(bytes24(anObjectId),float(anRole)/255.0);
 partMaterial=vec4(bytes24(anPartId),float(v_mat)/255.0);
}`;
const anDataProgram=AN_CONFIG.variant==='anime'?compileProg(VS_SOLID,anDataFS):null;
if(anDataProgram){
 const bi=gl.getUniformBlockIndex(anDataProgram,'SceneUBO');
 if(bi===gl.INVALID_INDEX)throw new Error('Missing scene UBO for data pass');
 gl.uniformBlockBinding(anDataProgram,bi,0);
}
function anReleaseTargets(){
 if(!anTargets)return;
 anTargets.textures.forEach(t=>gl.deleteTexture(t));gl.deleteFramebuffer(anTargets.fbo);anTargets=null;
}
function anEnsureTargets(){
 if(anTargets&&anTargets.w===W&&anTargets.h===H&&anTargets.depth===tDepth)return;
 anReleaseTargets();
 if(gl.getParameter(gl.MAX_DRAW_BUFFERS)<3)throw new Error('Three data outputs required');
 const textures=Array.from({length:3},()=>mkTex2D(W,H,gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,false));
 const fbo=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,fbo);
 textures.forEach((t,i)=>gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0+i,gl.TEXTURE_2D,t,0));
 gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.TEXTURE_2D,tDepth,0);
 gl.drawBuffers([gl.COLOR_ATTACHMENT0,gl.COLOR_ATTACHMENT1,gl.COLOR_ATTACHMENT2]);
 if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw new Error('Anime data FBO incomplete');
 anTargets={w:W,h:H,depth:tDepth,textures,fbo};
}
function anDrawData(){
 if(anDisposed)throw new Error('Adapter disposed');
 if(gravelChunks!==0||leafInstanceCount!==0)throw new Error('Dynamic/instanced geometry outside this pilot scope');
 anEnsureTargets();gl.bindFramebuffer(gl.FRAMEBUFFER,anTargets.fbo);gl.viewport(0,0,W,H);
 const dither=gl.isEnabled(gl.DITHER);gl.disable(gl.DITHER);gl.disable(gl.BLEND);gl.disable(gl.CULL_FACE);
 for(let i=0;i<3;i++)gl.clearBufferfv(gl.COLOR,i,new Float32Array(4));
 // Same vertex transform and native scene depth; data pass never overwrites the depth.
 gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.depthMask(false);
 gl.useProgram(anDataProgram);gl.bindVertexArray(vaoSolid);
 for(const {item,start,count} of weaveDraws){
  const b=anByPart.get(item.id);if(!b)throw new Error('Unbound part '+item.id);
  gl.uniform1ui(gl.getUniformLocation(anDataProgram,'anObjectId'),b.object_pick);
  gl.uniform1ui(gl.getUniformLocation(anDataProgram,'anPartId'),b.part_pick);
  gl.uniform1i(gl.getUniformLocation(anDataProgram,'anRole'),b.role);
  gl.drawElements(gl.TRIANGLES,count,gl.UNSIGNED_INT,start*4);
 }
 gl.depthMask(true);gl.disable(gl.DEPTH_TEST);gl.bindVertexArray(null);
 if(dither)gl.enable(gl.DITHER);
}
function anBindPost(){
 for(const [i,name] of ['anNormals','anObjects','anParts'].entries()){
  gl.activeTexture(gl.TEXTURE0+6+i);gl.bindTexture(gl.TEXTURE_2D,anTargets.textures[i]);
  gl.uniform1i(gl.getUniformLocation(pPost,name),6+i);
 }
 gl.uniform1i(gl.getUniformLocation(pPost,'anDebug'),anDebugMode);
}
async function anDigest(bytes){
 if(!globalThis.crypto?.subtle)throw new Error('Secure localhost WebCrypto required');
 return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(n=>n.toString(16).padStart(2,'0')).join('');
}
async function anMetadata(){
 if(!anIdentity){
  const dbg=gl.getExtension('WEBGL_debug_renderer_info');
  const renderer=String(dbg?gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER));
  anIdentity={source_sha256:AN_CONFIG.source_sha256,
   vertices_sha256:await anDigest(weaveVertices),indices_sha256:await anDigest(weaveIndices),
   renderer,browser:navigator.userAgent,parts:anBound.length,seed:sceneSeed,
   software_renderer:/swiftshader|llvmpipe|software/i.test(renderer),
   target:'native_raw_webgl2_preview',production_ready:false,native_oriverse_verified:false};
 }
 return {...anIdentity,variant:AN_CONFIG.variant,resolution:[canvas.width,canvas.height],hdr:HDR_IFMT===gl.RGBA16F};
}
function anApply(s){
 F.flying=false;F.flyT=0;keysHeld.clear();activeRound=8;activePose=0;semanticIdPass=false;weaveIdMode=null;
 [F.cx,F.cy,F.cz]=s.eye;F.fov=s.fov;
 const dx=s.target[0]-F.cx,dy=s.target[1]-F.cy,dz=s.target[2]-F.cz;
 F.yaw=atan2(dx,-dz);F.pit=atan2(dy,hypot(dx,dz));renderTimeSec=s.time;
}
window.__ANIME10={
 async ready(){
  if(!window.__SCENE_READY__)throw new Error('Native scene not ready');
  if(HDR_IFMT!==gl.RGBA16F)throw new Error('Strict pilot requires native HDR support');
  return anMetadata();
 },
 metadata:anMetadata,
 async seekFrame(frame){
  if(anBusy||anDisposed||gl.isContextLost())throw new Error('Busy/disposed/context-lost');
  anBusy=true;
  try{
   const state=frameState(frame);anApply(state);renderFrame();
   const error=gl.getError();if(error)throw new Error('WebGL error '+error);
   return {state,identity:await anMetadata()};
  }finally{anBusy=false;}
 },
 seekPose(pose){
  if(!Number.isInteger(pose)||pose<0||pose>=POSES.length)throw new RangeError('pose');
  F.flying=false;keysHeld.clear();activeRound=8;activePose=pose;semanticIdPass=false;weaveIdMode=null;
  aimPose(POSES[pose],8);renderTimeSec=(sceneSeed%97)*0.13;renderFrame();
 },
 debug(mode){
  if(AN_CONFIG.variant!=='anime'||![0,1,2,3].includes(mode))throw new Error('Debug only supported by anime variant');
  anDebugMode=mode;renderFrame();
 },
 validateGpuIds(){
  if(!anTargets)throw new Error('Data targets not rendered');
  const objects=new Set(anBound.map(p=>p.object_pick)),parts=new Set(anBound.map(p=>p.part_pick));
  const results={};gl.bindFramebuffer(gl.READ_FRAMEBUFFER,anTargets.fbo);
  try{
   for(const [attachment,allowed,label] of [[1,objects,'object'],[2,parts,'part']]){
    gl.readBuffer(gl.COLOR_ATTACHMENT0+attachment);
    const pixels=new Uint8Array(W*H*4);gl.readPixels(0,0,W,H,gl.RGBA,gl.UNSIGNED_BYTE,pixels);
    const seen=new Set();let samples=0;
    for(let i=0;i<pixels.length;i+=4){
     const id=pixels[i]*65536+pixels[i+1]*256+pixels[i+2];
     if(id===0)continue;if(!allowed.has(id))throw new Error('Corrupt GPU '+label+' ID '+id);
     seen.add(id);samples++;
    }
    if(samples<100||seen.size<2)throw new Error('Insufficient visible geometry for ID check');
    results[label]={pixels:samples,unique_ids:seen.size,all_ids_exact:true};
   }
  }finally{gl.bindFramebuffer(gl.READ_FRAMEBUFFER,null);}
  return results;
 },
 dispose(){anReleaseTargets();if(anDataProgram)gl.deleteProgram(anDataProgram);anDisposed=true;}
};
canvas.addEventListener('webglcontextlost',()=>{anDisposed=true;});
