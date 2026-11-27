/** Resources/evidence for the native renderer adapter; no replacement renderer. */
export async function sha256(value) {
  const data=typeof value==='string'?new TextEncoder().encode(value):value;
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),b=>b.toString(16).padStart(2,'0')).join('');
}
export function makeAlbedoTile(seed, size=128) {
  if(!Number.isSafeInteger(seed)||seed<0||seed>0xffffffff||!Number.isInteger(size)||size<8||size>512||(size&(size-1)))throw new RangeError('Invalid tile seed or power-of-two size');
  let state=seed>>>0;const random=()=>{state=(Math.imul(state,1664525)+1013904223)>>>0;return state/4294967296;};
  const phases=Array.from({length:9},()=>random()*Math.PI*2), data=new Uint8Array(size*size*4),sum=[0,0,0];
  for(let y=0;y<size;y++)for(let x=0;x<size;x++) {
    const u=2*Math.PI*x/size,v=2*Math.PI*y/size,i=4*(y*size+x);
    for(let c=0;c<3;c++) {
      const value=0.5+0.11*Math.sin(2*u+v+phases[c])+0.07*Math.cos(u-3*v+phases[c+3])+0.035*Math.sin(11*u+7*v+phases[c+6])+0.025*(random()-0.5);
      data[i+c]=Math.round(Math.max(0,Math.min(1,value))*255);sum[c]+=data[i+c]/255;
    }
    data[i+3]=255;
  }
  return {data,size,mean:sum.map(v=>v/(size*size)),authority:'designed',seed};
}
export function createAlbedoResource(gl,{seed,strength=0.25,scale=0.7,unit=7}={}) {
  if(!Number.isFinite(strength)||strength<0||strength>0.5||!Number.isFinite(scale)||scale<=0||scale>100)throw new RangeError('Invalid albedo controls');
  if(!Number.isInteger(unit)||unit<0||unit>=gl.getParameter(gl.MAX_TEXTURE_IMAGE_UNITS))throw new RangeError('Texture unit unavailable');
  const tile=makeAlbedoTile(seed),texture=gl.createTexture(),locations=new WeakMap();
  if(!texture)throw new Error('Albedo allocation failed');
  const active=gl.getParameter(gl.ACTIVE_TEXTURE);gl.activeTexture(gl.TEXTURE0+unit);
  const bound=gl.getParameter(gl.TEXTURE_BINDING_2D);
  gl.bindTexture(gl.TEXTURE_2D,texture);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,tile.size,tile.size,0,gl.RGBA,gl.UNSIGNED_BYTE,tile.data);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.REPEAT);
  gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
  gl.generateMipmap(gl.TEXTURE_2D);gl.bindTexture(gl.TEXTURE_2D,bound);gl.activeTexture(active);
  return {
    digest:sha256(tile.data),mean:tile.mean,authority:'designed',
    bind(program) {
      let loc=locations.get(program);
      if(!loc){loc={};for(const name of ['tbAlbedo','tbMean','tbSeed','tbStrength','tbScale'])loc[name]=gl.getUniformLocation(program,name);locations.set(program,loc);}
      const prev=gl.getParameter(gl.ACTIVE_TEXTURE);
      gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,texture);
      gl.uniform1i(loc.tbAlbedo,unit);gl.uniform3fv(loc.tbMean,tile.mean);gl.uniform1ui(loc.tbSeed,seed);
      gl.uniform1f(loc.tbStrength,strength);gl.uniform1f(loc.tbScale,scale);gl.activeTexture(prev);
    },
    dispose(){gl.deleteTexture(texture);}
  };
}

/** SHA-256 of actual ARRAY/ELEMENT upload transcript, not merely mesh counts. */
export function trackGeometryUploads(gl) {
  const ids=new WeakMap(),records=[],original={},wrapped={};let sequence=0,bytes=0;
  const push=(name,args)=>{
    const target=args[0];if(target!==gl.ARRAY_BUFFER&&target!==gl.ELEMENT_ARRAY_BUFFER)return;
    const b=gl.getParameter(target===gl.ARRAY_BUFFER?gl.ARRAY_BUFFER_BINDING:gl.ELEMENT_ARRAY_BUFFER_BINDING);
    if(!b)throw new Error('Geometry upload missing bound buffer');
    if(!ids.has(b))ids.set(b,++sequence);
    const isData=name==='bufferData', src=isData?args[1]:args[2], offset=isData?0:args[1];
    let raw;
    if(typeof src==='number') raw=new Uint8Array(0);
    else {
      const buffer=ArrayBuffer.isView(src)?src.buffer:src;
      if(!(buffer instanceof ArrayBuffer))throw new TypeError('Unsupported geometry upload');
      const bpe=src.BYTES_PER_ELEMENT??1,start=(src.byteOffset??0)+(args[3]??0)*bpe;
      // bufferData srcOffset is argument 3; bufferSubData uses the same position.
      const length=args[4]?args[4]*bpe:(src.byteLength-(args[3]??0)*bpe);
      raw=new Uint8Array(buffer,start,length).slice();
    }
    bytes+=raw.length;
    if(bytes>256*1024*1024||records.length>2048)throw new RangeError('Geometry evidence budget exceeded');
    records.push(sha256(raw).then(hash=>({operation:name,buffer_id:ids.get(b),target,offset,allocation:typeof src==='number'?src:raw.length,sha256:hash})));
  };
  for(const name of ['bufferData','bufferSubData']) {
    original[name]=gl[name];wrapped[name]=function(...args){const r=original[name].apply(gl,args);push(name,args);return r;};gl[name]=wrapped[name];
  }
  return {
    async digest(){if(!records.length)throw new Error('No geometry upload evidence');return sha256(JSON.stringify(await Promise.all(records)));},
    dispose(){for(const name of Object.keys(original))if(gl[name]===wrapped[name])gl[name]=original[name];}
  };
}

/** Same controlled input, NOT a 7-gate acceptance decision. */
export function assertComparable(a,b) {
  for(const key of ['source_sha256','geometry_sha256','state_sha256','settings_sha256']) {
    if(typeof a?.[key]!=='string'||!/^[0-9a-f]{64}$/.test(a[key])||a[key]!==b?.[key])throw new Error(`A/B identity mismatch: ${key}`);
  }
  if(JSON.stringify(a.resolution)!==JSON.stringify(b.resolution))throw new Error('A/B identity mismatch: resolution');
  if(!['baseline','tiled','stochastic'].includes(a.variant)||!['baseline','tiled','stochastic'].includes(b.variant))throw new Error('Unknown variant');
  return true;
}
