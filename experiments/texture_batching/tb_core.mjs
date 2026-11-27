/** Isolated CPU helpers. Not a renderer, collector, benchmark, or QA approval. */
function finite(value, name, minimum = 0, strictlyPositive = false) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < minimum ||
      (strictlyPositive && value === 0)) throw new TypeError(`Invalid ${name}`);
  return value;
}
function integer(value, name, minimum = 0) {
  finite(value, name, minimum);
  if (!Number.isSafeInteger(value)) throw new TypeError(`Invalid ${name}`);
  return value;
}
function vector(value, length, name) {
  if (!Array.isArray(value) || value.length !== length ||
      !Array.from(value).every(x => typeof x === 'number' && Number.isFinite(x))) {
    throw new TypeError(`Invalid ${name}`);
  }
}
function text(value, name) {
  if (typeof value !== 'string' || !value.trim() || value.length > 512) {
    throw new TypeError(`Invalid ${name}`);
  }
}
function stats(values) {
  if (!values.length) return {mean_ms: null, p50_ms: null, p95_ms: null};
  const sorted = [...values].sort((a,b) => a-b);
  const rank = p => sorted[Math.max(0, Math.ceil(sorted.length*p)-1)];
  // Divide before summing to avoid overflow on otherwise finite input.
  return {mean_ms: values.reduce((s,v) => s+v/values.length,0), p50_ms:rank(0.5), p95_ms:rank(0.95)};
}

/**
 * Analyze caller-supplied timing records. Does NOT capture WebGL telemetry.
 * frame_interval_ms must be actual presentation-loop interval; cpu_submit_ms
 * is different. A collector must invalidate every pending query affected by a
 * GPU disjoint event before passing records here. Missing GPU time stays null.
 */
export function summarizeProfile(frames, metadata, options = {}) {
  if (!metadata || !['measured','synthetic_test'].includes(metadata.authority)) {
    throw new TypeError('Invalid metadata authority');
  }
  for (const name of ['scene_sha256','camera_path_sha256']) {
    if (typeof metadata[name] !== 'string' || !/^[0-9a-f]{64}$/i.test(metadata[name])) {
      throw new TypeError(`Invalid ${name}`);
    }
  }
  for (const name of ['runtime','device','quality_profile']) text(metadata[name],name);
  vector(metadata.resolution,2,'resolution');
  metadata.resolution.forEach(v=>integer(v,'resolution',1));
  const warmup = options.warmup_frames ?? 0;
  const minimum = options.min_frames ?? 30;
  const target = options.target_fps ?? 60;
  integer(warmup,'warmup_frames'); integer(minimum,'min_frames',1);
  finite(target,'target_fps',0,true);
  if (!Array.isArray(frames) || frames.length > 100000 || frames.length-warmup < minimum) {
    throw new RangeError('Insufficient or excessive frame samples');
  }
  for (const f of frames) {
    if (!f || typeof f !== 'object') throw new TypeError('Invalid frame record');
    finite(f.frame_interval_ms,'frame_interval_ms',0,true);
    finite(f.cpu_submit_ms,'cpu_submit_ms');
    integer(f.draw_calls,'draw_calls'); integer(f.triangles,'triangles');
    if (!f.pass_calls || typeof f.pass_calls !== 'object' || Array.isArray(f.pass_calls)) {
      throw new TypeError('Invalid pass_calls');
    }
    const passes=Object.entries(f.pass_calls);
    let total=0;
    for (const [name,count] of passes) {
      text(name,'pass_calls name'); total += integer(count,'pass_calls count');
    }
    if (total !== f.draw_calls) throw new RangeError('pass_calls must sum to draw_calls');
    if (f.gpu_ms != null) finite(f.gpu_ms,'gpu_ms');
    if (typeof f.gpu_disjoint !== 'boolean') throw new TypeError('Invalid gpu_disjoint');
  }
  const records=frames.slice(warmup), n=records.length;
  const frame=stats(records.map(f=>f.frame_interval_ms));
  const gpu=records.filter(f=>!f.gpu_disjoint && f.gpu_ms!=null).map(f=>f.gpu_ms);
  const passMeans=Object.create(null);
  for (const f of records) for (const [name,count] of Object.entries(f.pass_calls)) {
    passMeans[name]=(passMeans[name]??0)+count/n;
  }
  return {
    schema:'image2scene.tb.profile-summary/1',
    authority:metadata.authority,
    metadata:{...metadata,resolution:[...metadata.resolution]},
    sample_count:n, warmup_frames_excluded:warmup,
    frame:{...frame,fps_estimate:1000/frame.mean_ms,target_fps:target,
      within_target_budget:frame.p95_ms<=1000/target},
    cpu_submit:stats(records.map(f=>f.cpu_submit_ms)),
    gpu:{...stats(gpu),status:gpu.length?'VALID_SAMPLES':'UNAVAILABLE',sample_count:gpu.length,
      discarded_disjoint_count:records.filter(f=>f.gpu_disjoint).length},
    draw_calls_mean:records.reduce((s,f)=>s+f.draw_calls/n,0),
    triangles_mean:records.reduce((s,f)=>s+f.triangles/n,0),
    pass_calls_mean:{...passMeans},
    telemetry_provenance:'CALLER_SUPPLIED_NOT_INDEPENDENTLY_VERIFIED',
    visual_acceptance:'PENDING_EVIDENCE',
    production_ready:false
  };
}

/** Equilateral triangular lattice in local UV space; reference for GLSL helper. */
export function triangleCell(uv) {
  vector(uv,2,'uv');
  if (uv.some(v=>Math.abs(v)>1e6)) throw new RangeError('uv exceeds local-coordinate budget');
  const gx=uv[0]-uv[1]/Math.sqrt(3), gy=2*uv[1]/Math.sqrt(3);
  const x=Math.floor(gx), y=Math.floor(gy), fx=gx-x, fy=gy-y;
  return fx+fy<=1
    ? {vertices:[[x,y],[x+1,y],[x,y+1]],weights:[1-fx-fy,fx,fy]}
    : {vertices:[[x+1,y+1],[x,y+1],[x+1,y]],weights:[fx+fy-1,1-fx,1-fy]};
}

/**
 * Linear-RGB, mean-centered blend. Variance correction assumes decorrelated
 * samples. This is NOT full histogram preservation. Clamp can change moments.
 */
export function blendCenteredRgb(colors, weights, meanLinear, varianceStrength=1) {
  if (!Array.isArray(colors) || colors.length!==3) throw new TypeError('Invalid colors');
  Array.from(colors).forEach(c=>vector(c,3,'colors'));
  vector(weights,3,'weights'); vector(meanLinear,3,'meanLinear');
  if (weights.some(w=>w<0 || w>1) || Math.abs(weights.reduce((a,b)=>a+b,0)-1)>1e-8) {
    throw new RangeError('weights must be nonnegative and sum to one');
  }
  if ([...colors.flat(),...meanLinear].some(v=>v<0 || v>1)) throw new RangeError('RGB outside [0,1]');
  finite(varianceStrength,'varianceStrength');
  if (varianceStrength>1) throw new RangeError('varianceStrength outside [0,1]');
  const gain=1+varianceStrength*(1/Math.hypot(...weights)-1);
  return meanLinear.map((mu,k)=>Math.min(1,Math.max(0,
    mu+gain*colors.reduce((s,c,i)=>s+weights[i]*(c[k]-mu),0))));
}
