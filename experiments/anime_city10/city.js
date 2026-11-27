// Embedded into the existing Image2Scene module scope; no replacement renderer.
let cityAnimeEnabled = true;
let cityGeometry = null;
const cityLerp = (a,b,t) => a+(b-a)*t;
function cityFrame(frame) {
  if (!Number.isInteger(frame) || frame<0 || frame>=240) throw new RangeError('Frame must be 0..239');
  const shot=frame<72?0:frame<168?1:2;
  const starts=[0,72,168], lengths=[72,96,72];
  const u=(frame-starts[shot])/(lengths[shot]-1), t=u*u*(3-2*u);
  const eyes=[[[22,6,68],[16,7,59]],[[11,5,35],[5,6.5,30]],[[10,27,16],[8,28,14]]];
  const targets=[[0,17,0],[0,23,0],[0,27,1]];
  return {frame,shot,time:frame/24,eye:eyes[shot][0].map((v,i)=>cityLerp(v,eyes[shot][1][i],t)),
    target:[...targets[shot]],fov:[43,55,42][shot]};
}
// Variable-section octagonal armor loft. The rings form designed chamfered planes.
function cityHull(b, rings, mat) {
  const contour=[[-.65,-1],[.65,-1],[1,-.65],[1,.65],[.65,1],[-.65,1],[-1,.65],[-1,-.65]];
  const rr=rings.map(([x,y,z,w,d])=>contour.map(([u,v])=>[x+u*w,y,z+v*d]));
  for(let k=0;k<rr.length-1;k++)for(let i=0;i<8;i++)
    b.addQuad(rr[k][i],rr[k+1][i],rr[k+1][(i+1)%8],rr[k][(i+1)%8],mat,0,0,0,0,.96,.2);
  for(const [k,rev] of [[0,true],[rr.length-1,false]]) {
    const p=rings[k].slice(0,3);
    for(let i=0;i<8;i++) {
      const a=rr[k][i],c=rr[k][(i+1)%8];
      b.addTri(p,rev?c:a,rev?a:c,mat);
    }
  }
}
function cityCable(b,a,c,sag,r=.04,mat=10) {
  const p=[];for(let i=0;i<=20;i++){const t=i/20;p.push([
    cityLerp(a[0],c[0],t),cityLerp(a[1],c[1],t)-4*sag*t*(1-t),cityLerp(a[2],c[2],t)]);}
  b.tube(p,r,6,true,mat);
}
function cityRobot(b) {
  for(const s of [-1,1]) {
    cityHull(b,[[s*3,0,1,1.7,3],[s*3,.5,1,2,3.3],[s*3,2.2,.3,1.5,2.5]],17);
    cityHull(b,[[s*3,1.7,0,1.25,1.6],[s*3.4,6.8,-.2,1.5,1.5],[s*3.2,9.3,-.5,1.15,1.2]],7);
    cityHull(b,[[s*3.2,7.7,1.1,.9,.6],[s*3.2,9.4,1.4,1.3,.7],[s*3.2,10.3,.6,1.0,.5]],15);
    b.tube([[s*3.2,10,-1.5],[s*3.2,10,1]],1.1,12,true,10);
    cityHull(b,[[s*3.2,10.3,-.4,1.1,1.1],[s*2.7,14.4,0,1.9,1.7],[s*2.4,16.1,0,1.5,1.4]],7);
  }
  cityHull(b,[[0,14.3,0,2.8,1.8],[0,16.2,0,3.6,2],[0,18.5,0,2.7,1.65]],17);
  for(let i=0;i<4;i++)cityHull(b,[[0,16.5+i*.75,0,2.6+i*.16,1.6],[0,16.95+i*.75,.1,2.8+i*.16,1.8]],16);
  cityHull(b,[[0,19,0,3.2,1.9],[0,22,.1,5.5,2.5],[0,24.3,0,4.6,2.2],[0,25,0,3.5,1.7]],7);
  for(const s of [-1,1]) {
    cityHull(b,[[s*2.7,21,2,1.35,.6],[s*3,23.4,2.2,2,.5],[s*2.7,24.1,1.7,1.5,.3]],15);
    b.tube([[s*4.6,23,0],[s*6,23,0]],1.5,12,true,10);
    cityHull(b,[[s*6,23,-.3,1.8,2],[s*7.1,27,-.6,1.35,1.4],[s*7.6,32,-1,.45,.6]],7);
    cityHull(b,[[s*7,26,-.5,.5,1.5],[s*7.5,30,-.7,.35,1.0],[s*7.6,31.5,-.8,.18,.5]],15);
    cityHull(b,[[s*6,22,0,1.3,1.4],[s*7,18,1,1.1,1.2],[s*7,16.5,1,1.3,1.3]],7);
    b.tube([[s*6.5,16,1],[s*7.5,16,1]],1.1,12,true,10);
    cityHull(b,[[s*7,16,1,1.4,1.4],[s*7.6,12,2,1.1,1.2],[s*7.6,11,2,.75,.9]],7);
    cityHull(b,[[s*7.6,11,2,.75,.8],[s*7.6,9.5,2,.8,.8]],17);
    for(let f=0;f<4;f++)b.tube([[s*7.6+(f-1.5)*.35,10.2,2.6],[s*7.6+(f-1.5)*.35,9,2.8],[s*7.6+(f-1.5)*.35,8.8,2.3]],.2,6,true,10);
    cityCable(b,[s*3.5,23,-2],[s*7,1,-13],4,.28,17);
  }
  b.meshLathe(0,24.3,0,[[.8,0,.9],[1.2,.4,1],[1.05,1.4,1],[.8,1.8,.9]],12,0,0,10);
  cityHull(b,[[0,25.6,0,1.1,1.4],[0,26.6,.2,2.0,1.8],[0,28.6,0,2.1,1.6],[0,29.7,-.2,1.3,1.15]],7);
  cityHull(b,[[0,25.9,1.5,.7,.7],[0,27.2,1.9,1.35,.7],[0,27.8,1.4,1.6,.3]],8);
  cityHull(b,[[0,27.4,1.7,1.6,.28],[0,28.2,1.65,1.8,.3],[0,28.45,1.4,1.7,.2]],10);
  for(const s of [-1,1])b.bevelBox(s*.8,27.98,1.98,1.0,.22,.10,.03,9,s*.08);
  cityHull(b,[[0,28.4,1.3,.35,.35],[0,31.5,2.7,.18,.22],[0,32.3,3.0,.015,.015]],15);
  for(const s of [-1,1])cityHull(b,[[s*1.7,27.2,-.2,.28,.8],[s*2.5,30,-.5,.12,.4],[s*2.4,30.6,-.7,.015,.02]],17);
}
function rebuildCity10(dims) {
  const b=new ProcMeshBuilder();
  b.bevelBox(0,-.22,-10,110,.4,110,.04,0);
  const originalZoneCount=SCENE_CFG.zones.length;
  // Buildings, recessed glazing, roof coping, conduits, antennas: actual geometry.
  for(let row=0;row<4;row++)for(let col=0;col<9;col++){
    const x=(col-4)*10+Math.sin(row*3+col)*1.4,z=-14-row*13;
    if(Math.abs(x)<10&&row<2)continue;
    const h=3+((row*7+col*11)%9)*.8,w=7+((row+col)%3),d=8;
    b.bevelBox(x,h/2,z,w,h,d,.12,col%2?1:2);
    b.bevelBox(x,h+.18,z,w+.35,.36,d+.35,.08,12);
    for(let k=0;k<3;k++)for(let j=0;j<Math.floor(h/2);j++){
      b.bevelBox(x+(k-1)*2,h-1-j*2,z+d/2+.025,1.2,1.05,.08,.025,10);
      b.bevelBox(x+(k-1)*2,h-1-j*2,z+d/2+.075,1.02,.88,.035,.008,(j+k+col)%4?3:9);
    }
    b.bevelBox(x+1,h+.65,z-1,1.7,1,1.4,.1,12);
    b.tube([[x-2,h,z],[x-2,h+2.4,z]],.045,6,true,10);
    b.tube([[x-3,h+2,z],[x-1,h+2,z]],.035,6,true,10);
    if(originalZoneCount===0)SCENE_CFG.zones.push({category:'building',x_m:x,z_m:z,w_m:w,d_m:d,height_m:h});
  }
  for(const [x,z,h] of [[-13,20,14],[13,24,17],[-17,-2,13],[18,-8,16]]) {
    b.tube([[x,0,z],[x,h,z]],.2,10,true,12);
    b.bevelBox(x,h-1,z,5,.24,.28,.05,10);
    b.bevelBox(x+.6,h-3,z,.7,1.1,.6,.1,12);
    for(let i=-2;i<=2;i++)b.meshLathe(x+i,h-1,z,[[.08,0,1],[.16,.1,1],[.13,.4,1],[.06,.55,1]],8,0,0,8);
  }
  for(let k=0;k<5;k++){
    cityCable(b,[-15+k*.5,13,20],[15+k*.5,16,24],1.7,.035);
    cityCable(b,[-17+k*.6,12,-2],[18+k*.6,15,-8],1.8,.03);
  }
  // Near framing utility structure provides true occlusion and parallax.
  b.bevelBox(-19,5,15,10,10,12,.15,2);
  for(let j=0;j<5;j++)b.bevelBox(-13.9,1.2+j*1.7,16,.18,.5,10,.02,12);
  for(let k=0;k<22;k++){
    const x=-45+k*4.2,z=-7+(k%3)*5;
    if(Math.abs(x)<11)continue;
    b.tube([[x,0,z],[x,5,z]],.14,8,true,5);
    for(let j=0;j<3;j++)b.meshLathe(x,1.6+j*1.3,z,[[.05,0,.7],[1.8-j*.25,.25,.8],[.02,2.8,1]],9,.08,0,20);
  }
  cityRobot(b);
  const empty=new ProcMeshBuilder();
  uploadSolidGeometry([null,b,empty,empty,empty,empty]);
  surfaceNetCount=0;gravelChunks=0;foliageBlades=0;leafInstanceCount=0;COLLIDERS=[];
  cityGeometry={vertices:new Float32Array(b.v),indices:new Uint32Array(b.i),triangles:b.i.length/3};
  rebuildVolumetricSkylight(dims);updateManifestStats();
}
window.KHOSAN_CITY10={
  seekFrame(frame){
    const s=cityFrame(frame);F.flying=false;F.flyT=0;keysHeld.clear();
    [F.cx,F.cy,F.cz]=s.eye;
    const d=s.target.map((v,i)=>v-s.eye[i]);
    F.yaw=Math.atan2(d[0],-d[2]);F.pit=Math.atan2(d[1],Math.hypot(d[0],d[2]));F.fov=s.fov;
    activePose=s.shot;renderTimeSec=s.time;renderFrame();gl.finish();
    const error=gl.getError();if(error!==gl.NO_ERROR)throw new Error('WebGL error '+error);
    return s;
  },
  setAnime(enabled){if(typeof enabled!=='boolean')throw new TypeError('boolean required');cityAnimeEnabled=enabled;},
  async metadata(){
    const ext=gl.getExtension('WEBGL_debug_renderer_info');
    const sha=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
    return {engine:'Image2Scene existing raw WebGL2',geometry:'ProcMeshBuilder',profile:cityAnimeEnabled?'cel_only_v0':'original_pbr',
      triangles:cityGeometry.triangles,vertex_sha256:await sha(cityGeometry.vertices),index_sha256:await sha(cityGeometry.indices),
      renderer:ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),
      width:canvas.width,height:canvas.height,hdr:HDR_IFMT===gl.RGBA16F,
      source_images_loaded:0,full_anime_v1:false,native_oriverse_verified:false,production_ready:false};
  }
};
