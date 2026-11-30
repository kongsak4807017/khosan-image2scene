import {sha256JSON} from './hash.mjs';
/** Values are an authored look contract, NOT a shader implementation. */
export function deriveLookState(look) {
  if(look?.coordinate_space!=='webgl-y-up') throw new TypeError('Explicit look coordinate_space=webgl-y-up required');
  const vec=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);
  if(!vec(look?.sun_direction)||Math.hypot(...look.sun_direction)===0) throw new TypeError('Nonzero finite sun direction required');
  for(const k of ['sun_color_linear','sky_color_linear']) if(!vec(look[k])||look[k].some(v=>v<0)) throw new TypeError('Invalid '+k);
  for(const k of ['exposure','fog_density','bloom_strength']) if(!Number.isFinite(look[k])||look[k]<0||(k==='exposure'&&look[k]===0)) throw new TypeError('Invalid '+k);
  if(!look.style_id?.trim()||!look.tone_mapping?.trim()) throw new TypeError('Style and tone-mapping identifiers required');
  const length=Math.hypot(...look.sun_direction);
  const sun_direction=Object.freeze(look.sun_direction.map(v=>v/length));
  const common={...look,sun_direction,sun_color_linear:Object.freeze([...look.sun_color_linear]),sky_color_linear:Object.freeze([...look.sky_color_linear])};
  return Object.freeze({...common,signature:sha256JSON(common),
    fog:Object.freeze({sun_direction,sky_color_linear:common.sky_color_linear,density:look.fog_density}),
    water:Object.freeze({sun_direction,sky_color_linear:common.sky_color_linear}),
    sky:Object.freeze({sun_direction,sun_color_linear:common.sun_color_linear})});
}
