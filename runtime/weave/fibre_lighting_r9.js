/* KHOSAN CPP06 R9 source-rooted real 3D fibre lighting/shadow and LOD.
 * Loaded ONLY inside an isolated Weave Context derivative. No photo overlays.
 * Input: deterministic C++20 7×f32 root/tip/phase source-grounded records.
 *
 * CPU work: one ArrayBuffer upload; GPU work: one instanced shadow and one
 * instanced lit ribbon draw per frame, bounded by deterministic camera LOD.
 * Rooted fibres do not mutate original master scene meshes or colliders.
 */
const KH_FIBRE_SOURCE_HASH="__KH_FIBRE_SHA__";
const KH_FIBRE_COUNT=__KH_FIBRE_ROOTS__;
const KH_FIBRE_BYTES="__KH_FIBRE_BASE64__";
const KH_FIBRE_PATCH=__KH_FIBRE_PATCH__;
let khFibreQuality="balanced",khFibreWindFrame=0;
let khFibreVAO=null,khFibreSourceUploaded=false,khFibreLastCount=0;
let khFibreLitDraws=0,khFibreShadowDraws=0,khFibreContactDraws=0;
const khFibreErrors=[],khFibreFrames=[0,30,60,90,120];
function khQualityScale(){
  return {cinematic:1.0,balanced:.72,mobile:.38}[khFibreQuality];
}
function khInstanceBudget(){
  const cx=(KH_FIBRE_PATCH[0]+KH_FIBRE_PATCH[1])*.5;
  const cz=(KH_FIBRE_PATCH[2]+KH_FIBRE_PATCH[3])*.5;
  const distance=Math.hypot(F.cx-cx,F.cz-cz,F.cy);
  // Deterministic gradual LOD; no camera-facing cards.
  const fade=Math.max(.24,1.0-Math.max(0,distance-4.0)*.038);
  return Math.min(KH_FIBRE_COUNT,Math.max(256,Math.floor(KH_FIBRE_COUNT*khQualityScale()*fade)));
}
function khInitFibres(){
  if(khFibreSourceUploaded)return;
  const binary=Uint8Array.from(atob(KH_FIBRE_BYTES),c=>c.charCodeAt(0));
  if(binary.byteLength!==KH_FIBRE_COUNT*28)
    throw Error("Source-bound C++20 fibre binary shape mismatch");
  const buf=gl.createBuffer(),vao=gl.createVertexArray();
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER,buf);
  gl.bufferData(gl.ARRAY_BUFFER,binary,gl.STATIC_DRAW);
  for(const [location,size,offset] of [[0,3,0],[1,3,12],[2,1,24]]){
    gl.enableVertexAttribArray(location);
    gl.vertexAttribPointer(location,size,gl.FLOAT,false,28,offset);
    gl.vertexAttribDivisor(location,1);
  }
  gl.bindVertexArray(null);
  const err=gl.getError();
  if(err)throw Error("Native R9 fibre instancing VBO GL error "+err);
  khFibreVAO=vao;khFibreSourceUploaded=true;
}
function khLitFibreProgram(){
  khInitFibres();
  const instances=khInstanceBudget();
  khFibreLastCount=instances;
  gl.useProgram(pKhFibreLit);
  gl.uniform1f(gl.getUniformLocation(pKhFibreLit,"uKhFibreClock"),(khFibreWindFrame===120?0:khFibreWindFrame/120*6.283185307179586));
  gl.uniform1f(gl.getUniformLocation(pKhFibreLit,"u_shadowRes"),SHADOW_RES);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D,tSh);
  gl.uniform1i(gl.getUniformLocation(pKhFibreLit,"tSh"),0);
  gl.bindVertexArray(khFibreVAO);
  gl.enable(gl.DEPTH_TEST);gl.depthMask(true);gl.disable(gl.CULL_FACE);
  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,instances);
  gl.bindVertexArray(null);
  const err=gl.getError();
  if(err)khFibreErrors.push({pass:"lit",err});
  khFibreLitDraws++;
}
function khShadowFibreProgram(){
  khInitFibres();
  const instances=khInstanceBudget();
  khFibreLastCount=instances;
  gl.useProgram(pKhFibreShadow);
  gl.uniform1f(gl.getUniformLocation(pKhFibreShadow,"uKhFibreClock"),(khFibreWindFrame===120?0:khFibreWindFrame/120*6.283185307179586));
  gl.bindVertexArray(khFibreVAO);
  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,instances);
  gl.bindVertexArray(null);
  const err=gl.getError();
  if(err)khFibreErrors.push({pass:"sun_depth",err});
  khFibreShadowDraws++;
}
function khContactShadowProgram(){
  khInitFibres();
  const count=khInstanceBudget();
  gl.useProgram(pKhFibreContact);
  gl.uniform1f(gl.getUniformLocation(pKhFibreContact,"uKhFibreClock"),
    (khFibreWindFrame===120?0:khFibreWindFrame/120*6.283185307179586));
  gl.bindVertexArray(khFibreVAO);
  gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);
  gl.depthMask(false);gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
  gl.disable(gl.CULL_FACE);
  gl.drawArraysInstanced(gl.TRIANGLE_STRIP,0,4,count);
  gl.disable(gl.BLEND);gl.depthMask(true);
  gl.depthFunc(gl.LESS);gl.bindVertexArray(null);
  const err=gl.getError();
  if(err)khFibreErrors.push({pass:"projected_contact",err});
  khFibreContactDraws++;
}
window.setKhFibreFrame=(frame)=>{
 if(!Number.isInteger(frame)||frame<0||frame>120)
    throw Error("Fibre animation frame must be integer 0..120");
 khFibreWindFrame=frame;
 renderFrame();
 return {frame,roots:KH_FIBRE_COUNT,source:KH_FIBRE_SOURCE_HASH,
         profile:khFibreQuality,scope:"WEAVE_CONTEXT_ONLY"};
};
window.setKhFibreQuality=(quality)=>{
 if(!["cinematic","balanced","mobile"].includes(quality))
   throw Error("Unknown source-verified Fibre LOD preset");
 khFibreQuality=quality;
 return window.__KH_FIBRE_LIGHT_STATUS();
};
window.__KH_FIBRE_LIGHT_STATUS=()=>({
 version:"khosan.cpp06.weave-fibre-lit-shadow-r9/1",
 sourceBinarySHA256:KH_FIBRE_SOURCE_HASH,sourceGroundPart:"Ground.terrain",
 excludedSourcePart:"Ground.footpath",sourceFiberRootCount:KH_FIBRE_COUNT,
 gpuUploaded:khFibreSourceUploaded,
 instancedCurrent:khFibreLastCount,
 qualityPreset:khFibreQuality,
 cameraDrivenLod:true,
 frame:khFibreWindFrame,
 hasSunLighting:true,
 receivesNativeShadowPCF:true,
 castsNativeShadowDepth:true,
 shadowDraws:khFibreShadowDraws,
 litDraws:khFibreLitDraws,
 contactShadowDraws:khFibreContactDraws,
 additionalProjectedContactShadow:true,
 materialShadowErrors:khFibreErrors.slice(),
 sourceGeometryModified:false,
 sourceCollisionModified:false,
 imageBillboard:false,
 oriverseEditorUsed:false,
 humanArtApproved:false
});
