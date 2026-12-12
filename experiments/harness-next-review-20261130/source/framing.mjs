const vector=(v,n)=>Array.isArray(v)&&v.length===n&&v.every(Number.isFinite);
const unit=v=>Number.isFinite(v)&&v>=0&&v<=1;
export function weaveToGL(point) {
  if(!vector(point,3)) throw new TypeError('Finite Weave [x,y,z] required');
  return [point[0]*0.01,point[2]*0.01,-point[1]*0.01];
}
export function frameSeconds(frame,fps) {
  if(!Number.isSafeInteger(frame)||frame<0||!Number.isSafeInteger(fps?.numerator)||fps.numerator<=0||!Number.isSafeInteger(fps?.denominator)||fps.denominator<=0) throw new TypeError('Nonnegative frame and positive rational FPS required');
  return frame*fps.denominator/fps.numerator;
}
export function framingTargetErrors(t) {
  const errors=[];
  if(!vector(t?.center,2)||!t.center.every(unit)) errors.push('center must be normalized');
  if(!vector(t?.center_tolerance,2)||!t.center_tolerance.every(unit)) errors.push('invalid center tolerance');
  if(!vector(t?.area_range,2)||!t.area_range.every(unit)||t.area_range[0]>t.area_range[1]) errors.push('invalid area range');
  if(!unit(t?.min_visible_fraction)) errors.push('invalid visibility target');
  if(!vector(t?.safe_rect,4)||!t.safe_rect.every(unit)||t.safe_rect[0]>=t.safe_rect[2]||t.safe_rect[1]>=t.safe_rect[3]) errors.push('invalid safe rectangle');
  return errors;
}
/** Telemetry must come from actual masks/projection. This helper cannot see pixels or judge beauty. */
export function evaluateFraming(target,m) {
  const errors=framingTargetErrors(target);
  if(errors.length) return errors.map(s=>'INVALID_TARGET: '+s);
  if(!vector(m?.center,2)||!m.center.every(unit)||!unit(m?.area)||!unit(m?.visible_fraction)||!vector(m?.bbox,4)||!m.bbox.every(unit)||m.bbox[0]>=m.bbox[2]||m.bbox[1]>=m.bbox[3]) return ['PENDING_MEASUREMENT: complete measured center/area/visibility/bbox required'];
  for(let axis=0;axis<2;axis++) if(Math.abs(m.center[axis]-target.center[axis])>target.center_tolerance[axis]) errors.push(`CENTER_${axis}_OUTSIDE_TARGET`);
  if(m.area<target.area_range[0]||m.area>target.area_range[1]) errors.push('HERO_AREA_OUTSIDE_TARGET');
  if(m.visible_fraction<target.min_visible_fraction) errors.push('HERO_OCCLUDED');
  if(m.bbox[0]<target.safe_rect[0]||m.bbox[1]<target.safe_rect[1]||m.bbox[2]>target.safe_rect[2]||m.bbox[3]>target.safe_rect[3]) errors.push('HERO_OUTSIDE_SAFE_RECT');
  return errors;
}
