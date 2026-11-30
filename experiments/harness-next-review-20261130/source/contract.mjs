import {isSHA256} from './hash.mjs';
import {framingTargetErrors} from './framing.mjs';
import {deriveLookState} from './look.mjs';
const text=v=>typeof v==='string'&&v.trim().length>0;
const id=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(v);
const arr=v=>Array.isArray(v)?v:[];
export function overrideApproved(o) {
  return o&&text(o.target_id)&&text(o.reason)&&text(o.approved_by)&&isSHA256(o.approval_sha256)&&['visibility','position','lighting'].includes(o.type)&&Number.isSafeInteger(o.from_frame)&&Number.isSafeInteger(o.to_frame)&&o.from_frame>=0&&o.to_frame>=o.from_frame;
}
/** Draft validation accepts unbound inputs with warnings; requireBindings makes them blockers. */
export function validateContract(c,{requireBindings=false}={}) {
  const errors=[],warnings=[];
  const require=(condition,message)=>{if(!condition) errors.push(message);};
  const binding=(condition,message)=>{if(!condition)(requireBindings?errors:warnings).push(message);};
  if(!c||typeof c!=='object'||Array.isArray(c)) return {errors:['CONTRACT_OBJECT_REQUIRED'],warnings};
  require(c.schema==='khosan.shot-contract/0.1-draft','SCHEMA_UNSUPPORTED');
  for(const k of ['project_id','set_id','revision']) require(id(c[k]),`INVALID_${k}`);
  require(c.rollout==='shadow','DRAFT_MUST_REMAIN_SHADOW');
  require(Number.isSafeInteger(c.seed)&&c.seed>=0&&c.seed<=0xffffffff,'EXPLICIT_UINT32_SEED_REQUIRED');
  require(c.renderer==='raw-webgl2','RENDERER_MUST_BE_EXPLICIT_RAW_WEBGL2_FOR_THIS_DRAFT');
  const ctx=c.canonical_context||{};
  for(const [k,v] of Object.entries({unit:'cm',up:'+Z',forward:'+X',left:'+Y',pivot:'bottom_center'})) require(ctx[k]===v,`CANONICAL_CONTEXT_${k}`);
  for(const k of ['build_sha256','geometry_sha256','collision_sha256']) binding(isSHA256(c.source_lock?.[k]),`UNBOUND_${k}`);
  try {deriveLookState(c.look);} catch(e) {errors.push('LOOK: '+e.message);}
  const refs=arr(c.references), refIDs=new Set();
  require(refs.length>0,'REFERENCES_EMPTY');
  for(const ref of refs) {
    require(id(ref?.reference_id)&&!refIDs.has(ref?.reference_id),'REFERENCE_ID_INVALID_OR_DUPLICATE');
    refIDs.add(ref?.reference_id);
    binding(text(ref?.path)&&isSHA256(ref?.sha256)&&text(ref?.source)&&text(ref?.permission),`UNBOUND_REFERENCE:${ref?.reference_id}`);
    require(['observed','measured','designed'].includes(ref?.authority),'REFERENCE_AUTHORITY_INVALID');
    binding(Array.isArray(ref?.observations)&&ref.observations.length>0&&ref.observations.every(text),`REFERENCE_OBSERVATIONS_MISSING:${ref?.reference_id}`);
  }
  const shots=arr(c.shots), shotIDs=new Set();require(shots.length>0,'SHOTS_EMPTY');
  for(const s of shots) {
    const sid=s?.shot_id;
    require(id(sid)&&!shotIDs.has(sid),'SHOT_ID_INVALID_OR_DUPLICATE');shotIDs.add(sid);
    require(id(s?.camera_id)&&text(s?.purpose),`SHOT_INTENT_MISSING:${sid}`);
    const targets=arr(s?.target_ids);require(targets.length>0&&targets.every(id)&&new Set(targets).size===targets.length,`TARGET_IDS_INVALID:${sid}`);
    require(Number.isSafeInteger(s?.fps?.numerator)&&s.fps.numerator>0&&Number.isSafeInteger(s?.fps?.denominator)&&s.fps.denominator>0,`FPS_INVALID:${sid}`);
    require(Number.isSafeInteger(s?.duration_frames)&&s.duration_frames>0,`DURATION_INVALID:${sid}`);
    const frames=arr(s?.review_frames);require(frames.length>0&&new Set(frames).size===frames.length&&frames.every(f=>Number.isSafeInteger(f)&&f>=0&&f<s.duration_frames),`REVIEW_FRAMES_INVALID:${sid}`);
    const sr=arr(s?.reference_ids);require(sr.length>0&&new Set(sr).size===sr.length&&sr.every(r=>refIDs.has(r)),`SHOT_REFERENCES_INVALID:${sid}`);
    const profiles=arr(s?.profiles),pids=new Set();require(profiles.length>0,`PROFILES_EMPTY:${sid}`);
    for(const p of profiles) {
      require(id(p?.profile_id)&&!pids.has(p?.profile_id),`PROFILE_ID_INVALID:${sid}`);pids.add(p?.profile_id);
      require(Number.isSafeInteger(p?.width)&&p.width>0&&Number.isSafeInteger(p?.height)&&p.height>0&&text(p?.quality_profile),`PROFILE_DIMENSIONS_INVALID:${sid}`);
      for(const error of framingTargetErrors(p?.framing)) errors.push(`FRAMING:${sid}:${error}`);
    }
    for(const k of ['camera','environment','actor','interaction']) require(typeof s?.motion?.[k]==='boolean',`MOTION_DECLARATION_MISSING:${sid}:${k}`);
    const details=arr(s?.details),dids=new Set();require(details.length>0,`DETAILS_EMPTY:${sid}`);
    for(const d of details) {
      require(id(d?.detail_id)&&!dids.has(d?.detail_id)&&targets.includes(d?.target_id)&&Number.isFinite(d?.minimum_projected_px)&&d.minimum_projected_px>0&&text(d?.reason),`DETAIL_INVALID:${sid}`);
      dids.add(d?.detail_id);
    }
    require(Array.isArray(s?.overrides),`OVERRIDES_MUST_BE_EXPLICIT:${sid}`);
    for(const o of arr(s?.overrides)) require(overrideApproved(o)&&o.to_frame<s.duration_frames,`OVERRIDE_UNAPPROVED:${sid}`);
  }
  require(shotIDs.has(c.intent?.hero_shot_id),'HERO_SHOT_UNRESOLVED');
  return {errors,warnings};
}
