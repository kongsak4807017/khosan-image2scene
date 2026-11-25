// The canonical context bakes frame states once. Preview, ID passes and shadows share them.
const cine = SCENE_CFG.weaveFacade.cinema;
const cineDynamic = new Set(cine.moving);
const cineFoliage = new Set(cine.sway);
const cineOffsets = new Map();
let cineState = cine.timeline.frames[0];
let cineHidden = new Set(cineState.hidden);
for (const [id, p] of Object.entries(cineState.offsets_cm)) cineOffsets.set(id, weavePointToGl(p));
renderTimeSec = cineState.time_s;
let cineDrawRanges = [];
const cineLocations = new Map();

function cineUniforms(prog) {
  if (!cineLocations.has(prog)) {
    cineLocations.set(prog, Object.fromEntries(
      ["u_cineShift", "u_cineSway", "u_cinePractical", "u_cinePracticalRGB",
        "u_cineWater", "u_cineWeather", "u_cineShelter", "u_cineEnabled"].map(name => [name, gl.getUniformLocation(prog, name)])
    ));
  }
  return cineLocations.get(prog);
}

function indexCinemaParts() {
  cineDrawRanges = [];
  for (const draw of weaveDraws) {
    const id = draw.item.owner;
    const sway = cineFoliage.has(id) && draw.item.id.includes(".Crown");
    const moving = cineDynamic.has(id);
    const name = moving ? id : "";
    const root = sway ? draw.item.origin[2] * .01 : null;
    const last = cineDrawRanges.at(-1);
    if (last && last.name === name && last.root === root && last.start + last.count === draw.start) {
      last.count += draw.count;
    } else {
      cineDrawRanges.push({name, root, start: draw.start, count: draw.count});
    }
  }
  COLLIDERS = weaveDraws.filter(({item}) => {
    const s = item.shape;
    if (!item.collision || s.type !== "box" || s.pitch !== 0 || cineDynamic.has(item.owner)) return false;
    const lo = item.origin[2] + s.center[2] - s.size[2] / 2;
    const hi = lo + s.size[2];
    return lo < 164 && hi > 54;
  }).map(({item}) => {
    const s = item.shape;
    const v = item.origin.map((x, i) => x + s.center[i]);
    const [cx,,cz] = weavePointToGl(v);
    return {id: item.id, type:"obb", cx, cz, hx: s.size[0] * .005, hz: s.size[1] * .005, yaw: 0};
  });
}

function drawCinemaParts(prog, ids = false) {
  const u = cineUniforms(prog);
  const pick = ids && gl.getUniformLocation(prog, "u_weave_pick");
  const source = ids ? weaveDraws : cineDrawRanges;
  for (const part of source) {
    const name = ids ? part.item.owner : part.name;
    if (cineHidden.has(name)) continue;
    const isCrown = ids ? (cineFoliage.has(name) && part.item.id.includes(".Crown")) : part.root !== null;
    const root = ids ? part.item.origin[2] * .01 : part.root;
    gl.uniform3fv(u.u_cineShift, cineOffsets.get(name) || [0,0,0]);
    gl.uniform2f(u.u_cineSway, isCrown ? cine.weather.wind_mps * cineState.gust * .016 : 0, root || 0);
    if (ids) gl.uniform1i(pick, weaveIdMode === "part" ? part.item.part_pick : part.item.object_pick);
    gl.drawElements(gl.TRIANGLES, part.count, gl.UNSIGNED_INT, part.start * 4);
  }
  gl.uniform3f(u.u_cineShift, 0,0,0);
  gl.uniform2f(u.u_cineSway, 0,0);
  if (ids) gl.uniform1i(pick, 0);
}

const cineDrop = cine.timeline.physics.droplet;
const cineDropPoint = cineDrop ? weavePointToGl(cineDrop.hit_cm) : [0,0,0];
const [cineRainX,cineRainZ,cineRainY] = cine.weather.rain_volume_cm.map(x => x * .01);
const cineRainCenter = weavePointToGl(cine.weather.rain_center_cm);
const cineShelter = cine.weather.shelter_box_cm.map(weavePointToGl);
const cineShelterXZ = [
  Math.min(cineShelter[0][0],cineShelter[1][0]), Math.max(cineShelter[0][0],cineShelter[1][0]),
  Math.min(cineShelter[0][2],cineShelter[1][2]), Math.max(cineShelter[0][2],cineShelter[1][2]),
];
const cinePractical = cine.practical && weavePointToGl(cine.practical.position_cm);
function bindCinemaLook(prog) {
  const u = cineUniforms(prog);
  gl.uniform1f(u.u_cineEnabled,1);
  const lamp = cine.practical;
  if (lamp) {
    gl.uniform4f(u.u_cinePractical, ...cinePractical, lamp.range_cm * .01);
    gl.uniform3fv(u.u_cinePracticalRGB, lamp.color_linear.map(v => v * lamp.intensity));
  }
  gl.uniform4f(u.u_cineWater, cineDropPoint[0],cineDropPoint[2],cineState.water_age_s,cine.water_radius_cm * .01);
  gl.uniform2f(u.u_cineWeather,cine.weather.wetness,cine.weather.mist);
  gl.uniform4fv(u.u_cineShelter,cineShelterXZ);
}

// Each streak is a tapered triangular prism in world space and tests the scene depth buffer.
const cineRainProg = cine.weather.rain_count ? compileProg(GL_COMMON + `
uniform vec3 u_rainCenter;
uniform vec3 u_rainVolume;
uniform vec4 u_rainShelter;
uniform vec3 u_rainParams;
out float v_rainAlpha;
out vec3 v_rainWP;

float rndRain(float k) { return fract(sin(k * 12.9898 + 13.7) * 43758.5453); }
void main() {
  float id = float(gl_InstanceID) + u_rainParams.z;
  float speed = 5.3 + 3.3 * rndRain(id + 19.1);
  float phase = fract(rndRain(id + 9.13) + u_cam.w * speed / u_rainVolume.y);
  float x = fract(rndRain(id + .41) + phase * u_rainParams.x / u_rainVolume.x);
  float z = rndRain(id + 4.31);
  vec3 p = u_rainCenter + vec3((x - .5) * u_rainVolume.x,
    (1.0-phase) * u_rainVolume.y, (z - .5) * u_rainVolume.z);
  bool underRoof = p.x > u_rainShelter.x && p.x < u_rainShelter.y
      && p.z > u_rainShelter.z && p.z < u_rainShelter.w && p.y < u_rainParams.y;
  float n = float(gl_VertexID / 6);
  int j = gl_VertexID % 6;
  bool tail = j == 2 || j >= 4;
  float turn = n + ((j == 1 || j == 2 || j == 4) ? 1.0 : 0.0);
  float angle = 2.0943951 * turn;
  float width = (tail ? .0011 : .0034) * (0.8 + .5 * rndRain(id + 24.31));
  vec3 q = p + vec3(width*cos(angle),0.0,width*sin(angle));
  if (tail) q += vec3(-u_rainParams.x*.027, speed*.029, 0.0);
  gl_Position = underRoof ? vec4(2.,2.,2.,1.) : u_vp * vec4(q,1.0);
  v_rainWP = q;
  float d = length(p-u_cam.xyz);
  v_rainAlpha = .23 * smoothstep(.28,2.4,d) * (1.-smoothstep(7.0,21.0,d)) * (tail ? .31 : 1.0);
}`, GL_COMMON + `
in float v_rainAlpha;
in vec3 v_rainWP;
out vec4 fragColor;
void main() {
  vec3 c = applyFog(vec3(.46,.62,.78) * (.65 + .23 * u_sun.w),v_rainWP,.61);
  fragColor = vec4(c * v_rainAlpha,v_rainAlpha);
}`) : null;

function drawCinemaRain() {
  if (!cineRainProg || semanticIdPass) return;
  gl.useProgram(cineRainProg);
  gl.bindVertexArray(vaoFS);
  gl.uniform3fv(gl.getUniformLocation(cineRainProg,"u_rainCenter"),cineRainCenter);
  gl.uniform3f(gl.getUniformLocation(cineRainProg,"u_rainVolume"),cineRainX,cineRainY,cineRainZ);
  gl.uniform4fv(gl.getUniformLocation(cineRainProg,"u_rainShelter"),cineShelterXZ);
  gl.uniform3f(gl.getUniformLocation(cineRainProg,"u_rainParams"),cine.weather.wind_mps*cineState.gust,
              Math.max(cineShelter[0][1],cineShelter[1][1]),(sceneSeed%217)+1);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
  gl.drawArraysInstanced(gl.TRIANGLES,0,18,cine.weather.rain_count);
  gl.disable(gl.BLEND);
}

function seekCinema(frame, cameraFrame = frame) {
  if (!Number.isInteger(frame) || frame < 0 || frame >= cine.timeline.frame_count)
    throw new RangeError("Frame outside the locked cut");
  cineState = cine.timeline.frames[frame];
  cineHidden = new Set(cineState.hidden);
  cineOffsets.clear();
  for (const [name, offset] of Object.entries(cineState.offsets_cm)) cineOffsets.set(name,weavePointToGl(offset));
  renderTimeSec = cineState.time_s;
  const camera = cine.timeline.frames[cameraFrame];
  if (!camera || !Number.isInteger(cameraFrame)) throw new RangeError("Camera frame outside the locked cut");
  const [x,y,z] = weavePointToGl(camera.eye_cm);
  const [tx,ty,tz] = weavePointToGl(camera.look_cm);
  F.cx=x; F.cy=y; F.cz=z; F.flying=false;
  F.yaw=atan2(tx-x,z-tz);
  F.pit=atan2(ty-y,hypot(tx-x,tz-z));
  F.fov=camera.fov;
  renderFrame();
  return {
    ...cineState, build_sha256: SCENE_CFG.weaveFacade.source_sha256,
    buffer:[gl.drawingBufferWidth,gl.drawingBufferHeight], error:gl.getError(),
  };
}

window.cinemaSeek = seekCinema;
window.cinemaProbeSupport = (x, y, z, owner) => supportFromWeaveMesh(x,y,z,owner);
window.cinemaState = () => ({...cineState, build_sha256:SCENE_CFG.weaveFacade.source_sha256});

function installCinemaControls() {
  window.cinemaSeek(0);
  if (isClean) return;
  const hud = document.getElementById("hud");
  hud.querySelector("h4").textContent = SCENE_CFG.name;
  const controls = document.createElement("div");
  controls.className = "btns";
  const play = document.createElement("button");
  play.textContent = "Play cut";
  const scrub = document.createElement("input");
  scrub.type = "range"; scrub.min = "0"; scrub.max = String(cine.timeline.frame_count - 1); scrub.value = "0";
  scrub.setAttribute("aria-label","Cut frame");
  controls.append(play,scrub);
  hud.prepend(controls);
  let start = null, first = 0;
  function tick(now) {
    if (start === null) return;
    const frame = Math.min(cine.timeline.frame_count - 1,first+Math.floor((now-start)*cine.timeline.fps*.001));
    if (frame !== cineState.frame) seekCinema(frame);
    scrub.value = String(frame);
    if (frame < cine.timeline.frame_count - 1) requestAnimationFrame(tick);
    else { start=null; play.textContent="Play cut"; }
  }
  play.addEventListener("click",() => {
    if (start !== null) {start=null;play.textContent="Play cut";return;}
    first=cineState.frame >= cine.timeline.frame_count-1 ? 0 : cineState.frame;
    start=performance.now();play.textContent="Pause";requestAnimationFrame(tick);
  });
  scrub.addEventListener("input",() => {start=null;play.textContent="Play cut";seekCinema(Number(scrub.value));});
}
