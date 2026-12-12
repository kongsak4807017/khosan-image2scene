/** Experimental STATIC Training Lodge pilot. No timer, mutable random state or rig. */
export const PILOT={fps:24,frames:240,width:720,height:1280};
const ROLES=Object.freeze({Grass:1,Timber:1,Tile:1,Glazing:3,Solar:3,Deck:1,
 PathStone:1,Interior:1,Steel:3,Concrete:1,Ridge:1,PanelGrid:3});
export function frameState(frame){
 if(!Number.isInteger(frame)||frame<0||frame>=PILOT.frames)throw new RangeError('frame must be 0..239');
 const u=frame/(PILOT.frames-1),s=0.6*u+0.4*u*u*(3-2*u);
 const a=0.52-0.82*s,r=19-2.5*s;
 const target=Object.freeze([1.6,3.55,0]);
 const eye=Object.freeze([target[0]+Math.cos(a)*r,7.5-1.4*s,Math.sin(a)*r]);
 return Object.freeze({frame,time:frame/PILOT.fps,eye,target,fov:49,shot_id:'continuous_orbit'});
}
export function idBytes(id){
 if(!Number.isInteger(id)||id<1||id>0xffffff)throw new RangeError('nonzero 24-bit ID required');
 return [(id>>>16)&255,(id>>>8)&255,id&255];
}
export function validateParts(parts){
 if(!Array.isArray(parts)||!parts.length)throw new TypeError('actual compiled parts required');
 const names=new Set(),picks=new Set(),owners=new Map(),ownerPicks=new Map();
 return parts.map(p=>{
  if(typeof p.id!=='string'||typeof p.owner!=='string'||names.has(p.id)||picks.has(p.part_pick))throw new TypeError('duplicate/invalid part');
  if(!Number.isInteger(p.slot)||p.slot<0||p.slot>23||!Object.hasOwn(ROLES,p.material))throw new TypeError('unmapped material/slot');
  idBytes(p.object_pick);idBytes(p.part_pick);
  if(owners.has(p.owner)&&owners.get(p.owner)!==p.object_pick)throw new TypeError('inconsistent object ID');
  if(ownerPicks.has(p.object_pick)&&ownerPicks.get(p.object_pick)!==p.owner)throw new TypeError('object ID collision');
  names.add(p.id);picks.add(p.part_pick);owners.set(p.owner,p.object_pick);ownerPicks.set(p.object_pick,p.owner);
  return Object.freeze({id:p.id,owner:p.owner,slot:p.slot,role:ROLES[p.material],object_pick:p.object_pick,part_pick:p.part_pick});
 });
}
