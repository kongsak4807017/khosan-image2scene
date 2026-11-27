/** CPU reference only. Not imported by the production renderer. */
export const ROLE_IDS = Object.freeze({
  painted_environment: 1, cel_character: 2, hero_prop: 3,
  foliage_mass: 4, sky_atmosphere: 5, graphic_fx: 6,
});
export const GATE_IDS = Object.freeze(['Source','Shape','Surface','Motion','Interaction','Performance','Revision']);
const ID = /^[A-Za-z][A-Za-z0-9_.-]{0,95}$/;
const SHA40 = /^[a-f0-9]{40}$/;
const SHA256 = /^[a-f0-9]{64}$/;
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
function demand(ok, message) { if (!ok) throw new TypeError(message); }
function record(x, at) {
  demand(x !== null && typeof x === 'object' && !Array.isArray(x), `${at}: expected object`);
}
function keys(x, names, at) {
  record(x, at);
  demand(Object.keys(x).length === names.length && names.every(k => own(x,k)), `${at}: fields must be ${names.join(', ')}`);
}
function number(x, lo, hi, at) {
  demand(typeof x === 'number' && Number.isFinite(x) && x >= lo && x <= hi, `${at}: expected finite number ${lo}..${hi}`);
}
function integer(x, lo, hi, at) {
  number(x, lo, hi, at); demand(Number.isSafeInteger(x), `${at}: expected safe integer`);
}
function identifier(x, at) { demand(typeof x === 'string' && ID.test(x), `${at}: invalid identifier`); }
function roles(map, at) {
  record(map, at);
  for (const [name, role] of Object.entries(map)) {
    identifier(name, at); demand(own(ROLE_IDS, role), `${at}.${name}: unknown style role`);
  }
}
/** Validate the complete v1 reference contract; does NOT bind scene resources. */
export function validateContract(x) {
  keys(x, ['schema','binding_status','project_id','source_revision','seed','coordinates','output','profile','material_roles','object_roles','shots','events'], 'contract');
  demand(x.schema === 'khosan.anime-reference/1', 'schema: expected khosan.anime-reference/1');
  demand(x.binding_status === 'UNBOUND_DESIGN_FIXTURE', 'reference contract cannot certify a bound production scene');
  identifier(x.project_id, 'project_id');
  demand(typeof x.source_revision === 'string' && SHA40.test(x.source_revision), 'source_revision: expected pinned 40-character commit');
  integer(x.seed, 0, 0xffffffff, 'seed');
  keys(x.coordinates, ['authoring','render'], 'coordinates');
  demand(x.coordinates.authoring === 'weave_cm_zup' && x.coordinates.render === 'gl_m_yup', 'coordinate contract mismatch');
  keys(x.output, ['width','height','fps','frame_count'], 'output');
  for (const k of ['width','height']) {
    integer(x.output[k], 64, 8192, `output.${k}`);
    demand(x.output[k] % 2 === 0, `output.${k}: require even dimensions`);
  }
  keys(x.output.fps, ['num','den'], 'output.fps');
  integer(x.output.fps.num, 1, 120000, 'fps.num');
  integer(x.output.fps.den, 1, 10000, 'fps.den');
  number(x.output.fps.num / x.output.fps.den, 1, 120, 'fps ratio');
  integer(x.output.frame_count, 1, 10000000, 'frame_count');
  keys(x.profile, ['id','renderer','strict','ink_width_px','paint_strength','paint_space'], 'profile');
  demand(x.profile.id === 'anime_painted_v1', 'unknown profile ID');
  demand(x.profile.renderer === 'raw_webgl2', 'reference target is raw_webgl2');
  demand(typeof x.profile.strict === 'boolean', 'profile.strict: expected boolean');
  number(x.profile.ink_width_px, 0, 4, 'ink_width_px');
  number(x.profile.paint_strength, 0, 1, 'paint_strength');
  demand(x.profile.paint_space === 'object', 'paint_space: object required');
  roles(x.material_roles, 'material_roles'); roles(x.object_roles, 'object_roles');
  demand(Array.isArray(x.shots) && x.shots.length > 0, 'shots: require nonempty array');
  let next = 0; const shotIds = new Set();
  for (const shot of x.shots) {
    keys(shot, ['id','start_frame','end_frame','camera_id','pose_hold'], 'shot');
    identifier(shot.id, 'shot.id'); identifier(shot.camera_id, 'camera_id');
    demand(!shotIds.has(shot.id), `duplicate shot ${shot.id}`); shotIds.add(shot.id);
    integer(shot.start_frame, 0, x.output.frame_count - 1, 'start_frame');
    integer(shot.end_frame, 1, x.output.frame_count, 'end_frame');
    demand(shot.start_frame === next && shot.end_frame > shot.start_frame, 'shots must be ordered, contiguous and nonempty');
    integer(shot.pose_hold, 1, 3, 'pose_hold'); next = shot.end_frame;
  }
  demand(next === x.output.frame_count, 'shots must cover frame_count exactly');
  demand(Array.isArray(x.events), 'events: expected array');
  const eventIds = new Set();
  for (const event of x.events) {
    keys(event, ['id','frame'], 'event'); identifier(event.id, 'event.id');
    integer(event.frame, 0, x.output.frame_count - 1, 'event.frame');
    demand(!eventIds.has(event.id), `duplicate event ${event.id}`); eventIds.add(event.id);
  }
  return x;
}
/** Absolute evaluation; inclusive start/exclusive end. No browser, timers or history. */
export function stateAtFrame(contract, frame) {
  const x = validateContract(contract);
  integer(frame, 0, x.output.frame_count - 1, 'frame');
  const shot = x.shots.find(s => frame >= s.start_frame && frame < s.end_frame);
  const poseFrame = shot.start_frame + Math.floor((frame - shot.start_frame) / shot.pose_hold) * shot.pose_hold;
  const seconds = f => f * x.output.fps.den / x.output.fps.num;
  const active = x.events.filter(e => e.frame <= frame).slice().sort((a,b) =>
    a.frame - b.frame || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)).map(e => e.id);
  return Object.freeze({frame, shot_id:shot.id, camera_id:shot.camera_id,
    world_time_s:seconds(frame), shot_time_s:seconds(frame-shot.start_frame),
    pose_frame:poseFrame, pose_time_s:seconds(poseFrame), active_events:Object.freeze(active)});
}
function vec3(v) {
  demand(Array.isArray(v) && v.length === 3, 'expected vec3 array');
  v.forEach(n => number(n, -1e9, 1e9, 'coordinate'));
}
export function weaveToGl(v) { vec3(v); return [v[0]*0.01, v[2]*0.01, -v[1]*0.01]; }
export function glToWeave(v) { vec3(v); return [v[0]*100, -v[2]*100, v[1]*100]; }
/** Bytes, not normalized floats. Zero is reserved for clear/background on GPU. */
export function encodeId24(id) {
  integer(id, 0, 0xffffff, 'id24'); return [(id >>> 16)&255, (id >>> 8)&255, id&255];
}
export function decodeId24(bytes) {
  demand((Array.isArray(bytes) || bytes instanceof Uint8Array) && bytes.length === 3, 'expected 3 ID bytes');
  bytes.forEach(n => integer(n, 0, 255, 'ID byte'));
  return bytes[0]*65536 + bytes[1]*256 + bytes[2];
}
/** Non-cryptographic, stateless uint32 hash. Keys identify samples, not call order. */
export function random01(seed, objectId, sampleIndex) {
  [seed, objectId, sampleIndex].forEach(n => integer(n,0,0xffffffff,'random key'));
  let h = (seed ^ Math.imul(objectId, 0x9e3779b1) ^ Math.imul(sampleIndex,0x85ebca6b)) >>> 0;
  h = Math.imul(h ^ (h >>> 16), 0x7feb352d) >>> 0;
  h = Math.imul(h ^ (h >>> 15), 0x846ca68b) >>> 0;
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}
export function resolveStyleRole(contract, objectId, materialId) {
  validateContract(contract); identifier(objectId,'objectId'); identifier(materialId,'materialId');
  if (own(contract.object_roles, objectId)) return contract.object_roles[objectId];
  if (own(contract.material_roles, materialId)) return contract.material_roles[materialId];
  throw new TypeError(`Unmapped style role: ${objectId}/${materialId}`);
}
/** Capability policy only; caller must still test actual FBO completeness. */
export function chooseTarget(renderer, caps, strict = true) {
  demand(renderer === 'raw_webgl2', 'native anime adapter is not verified');
  record(caps, 'caps'); demand(typeof strict === 'boolean', 'strict must be boolean');
  demand(caps.webgl2 === true, 'WebGL2 required');
  integer(caps.max_draw_buffers, 4, 64, 'max_draw_buffers');
  integer(caps.max_color_attachments, 4, 64, 'max_color_attachments');
  demand(typeof caps.float_color === 'boolean', 'float_color must be boolean');
  if (caps.float_color) return 'anime_hdr';
  demand(!strict, 'EXT_color_buffer_float required for strict HDR target');
  return 'anime_ldr_preview';
}
/** Structural policy assessment only. Never substitutes for reading/hash-checking evidence. */
export function assessGates(gates, revision, dynamic) {
  demand(typeof revision === 'string' && (SHA40.test(revision) || SHA256.test(revision)), 'invalid expected revision');
  demand(typeof dynamic === 'boolean', 'dynamic must be boolean');
  const issues = [], seen = new Set();
  if (!Array.isArray(gates)) return {policy_ready:false, artifacts_verified:false, issues:['gates must be an array']};
  for (const gate of gates) {
    if (!gate || !GATE_IDS.includes(gate.gate_id)) { issues.push('unknown gate'); continue; }
    if (seen.has(gate.gate_id)) issues.push(`duplicate ${gate.gate_id}`);
    seen.add(gate.gate_id);
    if (gate.revision !== revision) issues.push(`stale ${gate.gate_id}`);
    const staticNA = !dynamic && ['Motion','Interaction'].includes(gate.gate_id) && gate.status === 'N/A - Static Scene';
    if (staticNA) continue;
    if (gate.status !== 'VERIFIED') issues.push(`not verified ${gate.gate_id}`);
    if (!Array.isArray(gate.evidence) || gate.evidence.length === 0 || gate.evidence.some(e =>
      !e || typeof e.path !== 'string' || e.path.length === 0 || typeof e.sha256 !== 'string' || !SHA256.test(e.sha256))) {
      issues.push(`missing or invalid evidence ${gate.gate_id}`);
    }
  }
  for (const id of GATE_IDS) if (!seen.has(id)) issues.push(`missing ${id}`);
  return {policy_ready:issues.length === 0, artifacts_verified:false, issues};
}
