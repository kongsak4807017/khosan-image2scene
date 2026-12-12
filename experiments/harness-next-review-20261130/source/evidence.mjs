import {mkdir,writeFile,readFile,lstat,realpath} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {sha256Bytes,isSHA256} from './hash.mjs';
const leaf=v=>typeof v==='string'&&/^[A-Za-z0-9][A-Za-z0-9._-]{0,159}$/.test(v)&&v!=='.'&&v!=='..';
export async function createRunDirectory(root,runId) {
  if(!leaf(runId)) throw new Error('UNSAFE_RUN_ID');
  await mkdir(root,{recursive:true});
  const base=await realpath(root),dir=join(base,runId);
  await mkdir(dir,{recursive:false}); // EEXIST is intentional: never overwrite an earlier run.
  return dir;
}
export async function saveArtifact(root,name,bytes) {
  if(!leaf(name)) throw new Error('UNSAFE_ARTIFACT_NAME');
  if(!Buffer.isBuffer(bytes)&&!(bytes instanceof Uint8Array)) throw new TypeError('Artifact bytes required');
  const base=await realpath(root);
  await writeFile(join(base,name),bytes,{flag:'wx',mode:0o600});
  return {path:name,sha256:sha256Bytes(bytes),bytes:bytes.length};
}
export async function verifyArtifact(root,ref) {
  try {
    if(!leaf(ref?.path)||!isSHA256(ref?.sha256)) return {ok:false,reason:'INVALID_ARTIFACT_REFERENCE'};
    const base=await realpath(root),path=resolve(base,ref.path),stat=await lstat(path);
    if(!stat.isFile()||stat.isSymbolicLink()) return {ok:false,reason:'ARTIFACT_NOT_REGULAR_FILE'};
    if(await realpath(path)!==path) return {ok:false,reason:'ARTIFACT_PATH_REDIRECTED'};
    const data=await readFile(path);
    if(sha256Bytes(data)!==ref.sha256) return {ok:false,reason:'ARTIFACT_HASH_MISMATCH'};
    if(ref.bytes!==undefined&&ref.bytes!==data.length) return {ok:false,reason:'ARTIFACT_SIZE_MISMATCH'};
    return {ok:true,data};
  } catch(error) {return {ok:false,reason:'ARTIFACT_UNREADABLE:'+error.code};}
}
/** Header validation only. Native integration must decode the PNG and inspect the rendered image. */
export function pngDimensions(bytes) {
  const sig=Buffer.from([137,80,78,71,13,10,26,10]);
  if(bytes.length<33||!bytes.subarray(0,8).equals(sig)||bytes.toString('ascii',12,16)!=='IHDR'||bytes.readUInt32BE(8)!==13) throw new Error('INVALID_PNG_HEADER');
  const width=bytes.readUInt32BE(16),height=bytes.readUInt32BE(20);
  if(!width||!height) throw new Error('INVALID_PNG_SIZE');
  return {width,height};
}
