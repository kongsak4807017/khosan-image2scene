import {createHash} from 'node:crypto';
/** Deterministic JSON only; this is a NEW fingerprint, not a replacement for legacy job keys. */
export function stableJSON(value) {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return JSON.stringify(value);
  if (typeof value === 'number' && Number.isFinite(value)) return JSON.stringify(value);
  if (Array.isArray(value)) {
    const items=[];
    for(let i=0;i<value.length;i++) {
      if (!(i in value)) throw new TypeError('Sparse arrays are not canonical JSON');
      items.push(stableJSON(value[i]));
    }
    return '['+items.join(',')+']';
  }
  if (value && typeof value==='object' && [Object.prototype,null].includes(Object.getPrototypeOf(value))) {
    return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+stableJSON(value[k])).join(',')+'}';
  }
  throw new TypeError('Only finite JSON data can be fingerprinted');
}
export function sha256Bytes(bytes) {return createHash('sha256').update(bytes).digest('hex');}
export function sha256JSON(value) {return sha256Bytes(Buffer.from(stableJSON(value),'utf8'));}
export const isSHA256=v=>typeof v==='string' && /^[a-f0-9]{64}$/.test(v);
