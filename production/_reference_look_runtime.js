// Optional reference-led optical effects from the procedural geometry and world-space volumes.
const rf = cine.look_fx;
const rfPlane = rf.reflection ? rf.reflection.plane_cm * .01 : 0;
let rfMirror = null;
let rfReflectionPasses = 0;
const rfLocations = new Map();

function referenceUniform(prog,name) {
  if (!rfLocations.has(prog)) rfLocations.set(prog,new Map());
  const list=rfLocations.get(prog);
  if (!list.has(name)) list.set(name,gl.getUniformLocation(prog,name));
  return list.get(name);
}

function referenceSunVisibility() {
  if (!rf.cloud) return 1;
  const a = .5 + .5 * Math.sin(renderTimeSec * TAU / rf.cloud.period_s + rf.cloud.phase);
  return 1 - rf.cloud.amount * a;
}

function reflectionTarget() {
  const w = Math.max(64,W >> 1), h = Math.max(64,H >> 1);
  if (rfMirror && rfMirror.w===w && rfMirror.h===h) return rfMirror;
  if (rfMirror) {
    gl.deleteFramebuffer(rfMirror.fb);
    gl.deleteRenderbuffer(rfMirror.depth);
    gl.deleteTexture(rfMirror.tex);
  }
  const tex=gl.createTexture(), db=gl.createRenderbuffer(), fb=gl.createFramebuffer();
  gl.activeTexture(gl.TEXTURE4);
  gl.bindTexture(gl.TEXTURE_2D,tex);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,w,h,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
  gl.bindRenderbuffer(gl.RENDERBUFFER,db);
  gl.renderbufferStorage(gl.RENDERBUFFER,gl.DEPTH_COMPONENT16,w,h);
  gl.bindFramebuffer(gl.FRAMEBUFFER,fb);
  gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,tex,0);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,db);
  const status=gl.checkFramebufferStatus(gl.FRAMEBUFFER);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);
  if (status!==gl.FRAMEBUFFER_COMPLETE) throw new Error("Planar reflection target is incomplete");
  rfMirror={tex,depth:db,fb,w,h};
  return rfMirror;
}

function bindReferenceLook(prog, mirrored = false) {
  gl.uniform1fv(referenceUniform(prog,"u_rfWet"),rf.wet_slots);
  if (rf.wood_grain) gl.uniform4fv(referenceUniform(prog,"u_rfGrain[0]"),rf.wood_grain);
  const strength=rf.reflection && rfMirror && !mirrored ? rf.reflection.strength : 0;
  gl.uniform4f(referenceUniform(prog,"u_rfMirrorState"),rfPlane,rf.reflection?.slot ?? -1,strength,mirrored ? 1 : 0);
  gl.activeTexture(gl.TEXTURE4);gl.bindTexture(gl.TEXTURE_2D,mirrored ? null : (rfMirror?.tex ?? null));
  gl.uniform1i(referenceUniform(prog,"u_rfMirror"),4);
}

function drawReferenceReflection(vp) {
  const target = reflectionTarget();
  const mirror = new Float32Array([1,0,0,0, 0,-1,0,0, 0,0,1,0, 0,2*rfPlane,0,1]);
  const cameraY=UBO_F[33];
  UBO_F.set(mat4Mul(vp,mirror),0);
  UBO_F[33]=2*rfPlane-cameraY;
  gl.bindBuffer(gl.UNIFORM_BUFFER,uboBuf);
  gl.bufferSubData(gl.UNIFORM_BUFFER,0,UBO_F);
  gl.bindFramebuffer(gl.FRAMEBUFFER,target.fb);
  gl.viewport(0,0,target.w,target.h);
  gl.depthMask(true);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LESS);
  gl.disable(gl.BLEND);gl.disable(gl.CULL_FACE);
  gl.clearColor(0,0,0,0);gl.clearDepth(1);
  gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  gl.useProgram(pSolid);
  bindSolidCommon(pSolid);
  bindCinemaLook(pSolid);
  bindReferenceLook(pSolid,true);
  gl.bindVertexArray(vaoSolid);
  drawCinemaParts(pSolid);
  gl.bindVertexArray(null);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);
  UBO_F.set(vp,0);
  UBO_F[33]=cameraY;
  gl.bufferSubData(gl.UNIFORM_BUFFER,0,UBO_F);
  rfReflectionPasses++;
}

function bindReferenceAtmosphere() {
  const v=rf.volume;
  const pos=v?weavePointToGl(v.center_cm):[0,0,0];
  const ext=v?weavePointToGl(v.extent_cm).map(Math.abs):[1,1,1];
  const speed=v?weavePointToGl(v.flow_cm_per_s):[0,0,0];
  gl.uniform4f(referenceUniform(pRays,"u_rfVolume"),...pos,v?.density ?? 0);
  gl.uniform3fv(referenceUniform(pRays,"u_rfVolumeSize"),ext);
  gl.uniform3fv(referenceUniform(pRays,"u_rfVolumeFlow"),speed);
  gl.uniform3fv(referenceUniform(pRays,"u_rfVolumeColor"),v?.color_linear ?? [0,0,0]);
}

window.referenceFxDiagnostics = () => ({
  reflectionPasses:rfReflectionPasses,
  reflectionSize:rfMirror ? [rfMirror.w,rfMirror.h] : null,
  cloudVisibility:referenceSunVisibility(),
  atmosphericVolume:rf.volume?.kind ?? null,
  dustFraction:rf.dust_fraction,
});
