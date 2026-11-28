// Absolute frame evaluation; source shot is NOT claimed to last ten seconds.
FILM_GRADE.bloom=0;FILM_GRADE.grain=0;FILM_GRADE.vignette=0;FILM_GRADE.saturation=0;
let rfFrame=0;
const baseP=RF_SPEC.camera.pitch_deg*Math.PI/180;
function rfSeek(n){
  if(!Number.isInteger(n)||n<0||n>=240)throw new RangeError('frame must be integer 0..239');
  rfFrame=n; const t=n/24,u=Math.max(0,Math.min(1,(t-2)/6.5)),e=u*u*(3-2*u);
  // First 2 seconds lock the measured reference framing; later motion is authored proof of depth.
  F.cx=.36*e;F.cy=RF_SPEC.camera.eye[1]+.035*e;F.cz=RF_SPEC.camera.eye[2]-.16*e;
  F.yaw=-.022*e;F.pit=baseP;F.fov=RF_SPEC.camera.fov_deg;F.flying=false;
  activeRound=5;semanticIdPass=false;renderTimeSec=0;renderFrame();gl.finish();
  return {frame:n,t,eye:[F.cx,F.cy,F.cz],pitch:F.pit,yaw:F.yaw,fov:F.fov,source_anchor_s:120,
    motion_provenance:RF_SPEC.motion_provenance,webgl_error:gl.getError()};
}
function rfProject(point){
  const cp=Math.cos(F.pit),sp=Math.sin(F.pit),sy=Math.sin(F.yaw),cy=Math.cos(F.yaw);
  const d=[point[0]-F.cx,point[1]-F.cy,point[2]-F.cz],fx=cp*sy,fz=-cp*cy;
  const dep=d[0]*fx+d[1]*sp+d[2]*fz;
  const xx=d[0]*cy+d[2]*sy,yy=d[0]*(-sy*sp)+d[1]*cp+d[2]*(cy*sp);
  const th=Math.tan(F.fov*Math.PI/360);return [.5+xx/(2*dep*th*(W/H)),.5-yy/(2*dep*th)];
}
window.REFERENCE_FIRST={
  spec:RF_SPEC,seekFrame:rfSeek,
  info:()=>({vertices:weaveVertices.length/14,triangles:weaveIndices.length/3,groups:weaveDraws,
    renderer:gl.getParameter(gl.RENDERER),vendor:gl.getParameter(gl.VENDOR),resolution:[W,H],
    landmarks:RF_SPEC.projection_landmarks.map(a=>({...a,actual_uv:rfProject(rfPoint(...a.uv,a.depth))})),
    anime_shader_enabled:false,geometry_only:true}),
  geometryBuffers:()=>{const enc=buf=>{const a=new Uint8Array(buf);let s='';for(let j=0;j<a.length;j+=8192)s+=String.fromCharCode(...a.subarray(j,j+8192));return btoa(s);};return {vertices:enc(weaveVertices.buffer),indices:enc(weaveIndices.buffer)};},
  diagnostic:(yawOffset=0)=>{rfSeek(0);F.yaw+=yawOffset;renderFrame();gl.finish();},
  ids:()=>{semanticIdPass=true;renderFrame();gl.finish();},
};
rfSeek(0);
// No independent RAF state mutation during capture. Interactive preview controls seek the same API.
window.__REFERENCE_FIRST_READY__=true;
