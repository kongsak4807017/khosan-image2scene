import {validateContract} from './contract.mjs';
import {sha256JSON} from './hash.mjs';
import {verifyArtifact,pngDimensions} from './evidence.mjs';
import {evaluateFraming} from './framing.mjs';
export const LEGACY_GATES=Object.freeze(['Source','Shape','Surface','Motion','Interaction','Performance','Revision']);
const nonempty=v=>typeof v==='string'&&v.trim().length>0;
const same=(a,b)=>sha256JSON(a)===sha256JSON(b);
const result=(status,reasons=[],checks=[])=>({schema:'khosan.shadow-assessment/0.1-draft',status,reasons,checks,
  release_allowed:false,visual_quality_verified:false,
  boundary:'Metadata/evidence-consistency checks only. Trusted native capture, authenticated review and production integration remain external.'});

/**
 * Conservative shadow assessor. Never issues a production approval.
 * File hashes establish byte consistency, not truth of a measurement or identity of a reviewer.
 */
export async function assessCandidate(contract,bundle,root) {
  try {
    const validation=validateContract(contract,{requireBindings:true});
    if(validation.errors.length) return result('BLOCKED',validation.errors);
    if(bundle?.schema!=='khosan.candidate-bundle/0.1-draft'||bundle.capture?.schema!=='khosan.capture/0.1-draft') return result('BLOCKED',['CAPTURE_BUNDLE_REQUIRED']);
    const cap=bundle.capture;
    if(cap.capture_kind!=='native') return result('BLOCKED',['FIXTURE_OR_NON_NATIVE_EVIDENCE']);
    const expectedIdentity={contract_sha256:sha256JSON(contract),...contract.source_lock};
    if(!cap.identity||!same(cap.identity,expectedIdentity)) return result('STALE',['CONTRACT_OR_BUILD_FINGERPRINT_CHANGED']);
    const shot=contract.shots.find(s=>s.shot_id===cap.scope?.shot_id);
    const profile=shot?.profiles.find(p=>p.profile_id===cap.scope?.profile_id);
    if(!shot||!profile) return result('BLOCKED',['SHOT_OR_PROFILE_NOT_REGISTERED']);
    const runtime=cap.runtime;
    if(!runtime||runtime.renderer!==contract.renderer||runtime.hardware_accelerated!==true||!['browser','gpu','driver'].every(k=>nonempty(runtime[k]))) return result('BLOCKED',['NATIVE_RUNTIME_METADATA_REQUIRED']);
    if(runtime.width!==profile.width||runtime.height!==profile.height||runtime.quality_profile!==profile.quality_profile) return result('FAILED',['RUNTIME_PROFILE_MISMATCH']);
    if(!nonempty(cap.builder_id)) return result('BLOCKED',['BUILDER_ID_REQUIRED']);
    if(!Array.isArray(cap.artifacts)||!cap.artifacts.length) return result('BLOCKED',['ARTIFACT_COVERAGE_EMPTY']);
    const ids=new Set(),paths=new Set(),loaded=new Map();
    for(const a of cap.artifacts) {
      if(!nonempty(a?.artifact_id)||!nonempty(a?.kind)||ids.has(a.artifact_id)||paths.has(a.path)) return result('FAILED',['DUPLICATE_OR_INVALID_ARTIFACT']);
      ids.add(a.artifact_id);paths.add(a.path);
      const verified=await verifyArtifact(root,a);
      if(!verified.ok) return result('FAILED',[`${a.artifact_id}:${verified.reason}`]);
      loaded.set(a.artifact_id,{record:a,data:verified.data});
    }
    const find=(kind,predicate=()=>true)=>cap.artifacts.filter(a=>a.kind===kind&&predicate(a));
    const parse=a=>JSON.parse(loaded.get(a.artifact_id).data.toString('utf8'));
    const checks=[];
    for(const refID of shot.reference_ids) {
      const declared=contract.references.find(r=>r.reference_id===refID);
      const refs=find('reference',r=>r.reference_id===refID);
      if(refs.length!==1) return result('BLOCKED',[`REFERENCE_COVERAGE:${refID}`]);
      if(refs[0].sha256!==declared.sha256) return result('FAILED',[`REFERENCE_HASH_MISMATCH:${refID}`]);
    }
    for(const frame of shot.review_frames) {
      const frames=find('frame',a=>a.frame===frame),probes=find('probe',a=>a.frame===frame);
      if(frames.length!==1||probes.length!==1) return result('BLOCKED',[`FRAME_OR_PROBE_COVERAGE:${frame}`]);
      const dimensions=pngDimensions(loaded.get(frames[0].artifact_id).data);
      if(dimensions.width!==profile.width||dimensions.height!==profile.height) return result('FAILED',[`FRAME_DIMENSIONS:${frame}`]);
      const p=parse(probes[0]);
      if(p.authority!=='measured'||p.frame!==frame||!Array.isArray(p.target_ids)||!same([...p.target_ids].sort(),[...shot.target_ids].sort())) return result('BLOCKED',[`UNBOUND_PROBE:${frame}`]);
      const framing=evaluateFraming(profile.framing,p.framing);
      if(framing.length) return result('FAILED',framing.map(e=>`${frame}:${e}`));
      if(!Array.isArray(p.details)) return result('BLOCKED',[`DETAIL_PROOF_MISSING:${frame}`]);
      for(const d of shot.details) {
        const measured=p.details.filter(x=>x.detail_id===d.detail_id&&x.target_id===d.target_id);
        if(measured.length!==1||!Number.isFinite(measured[0].projected_px)) return result('BLOCKED',[`DETAIL_PROOF_MISSING:${frame}:${d.detail_id}`]);
        if(measured[0].projected_px<d.minimum_projected_px) return result('FAILED',[`DETAIL_BELOW_PROJECTED_TARGET:${frame}:${d.detail_id}`]);
      }
      checks.push(`framing/detail receipts cover frame ${frame}`);
    }
    // Camera, environment and lighting animation matter even when the legacy rig gate says static.
    const temporalRequired=Object.values(shot.motion).some(Boolean);
    if(temporalRequired) {
      const clips=find('motion-clip'),strips=find('motion-strip'),reports=find('motion-report');
      if(clips.length!==1||strips.length!==1||reports.length!==1) return result('BLOCKED',['TEMPORAL_PROOF_REQUIRED']);
      pngDimensions(loaded.get(strips[0].artifact_id).data);
      const report=parse(reports[0]);
      if(report.authority!=='measured'||report.clip_sha256!==clips[0].sha256||report.decoded_frames!==shot.duration_frames||!same(report.fps,shot.fps)) return result('BLOCKED',['TEMPORAL_RECEIPT_MISMATCH']);
      checks.push('motion clip/strip and declared decode receipt present; host must validate decoder provenance');
    }
    const legacyArtifact=await verifyArtifact(root,bundle.legacy_receipt);
    if(!legacyArtifact.ok) return result('BLOCKED',['LEGACY_RECEIPT_REQUIRED:'+legacyArtifact.reason]);
    const legacy=JSON.parse(legacyArtifact.data.toString('utf8'));
    if(legacy.schema!=='khosan.legacy-receipt/0.1-draft'||!legacy.identity||!legacy.scope||!same(legacy.identity,cap.identity)||!same(legacy.scope,cap.scope)) return result('STALE',['LEGACY_RECEIPT_SCOPE_OR_REVISION_MISMATCH']);
    if(loaded.get(legacy.source_artifact_id)?.record.kind!=='legacy-audit') return result('BLOCKED',['ORIGINAL_LEGACY_AUDIT_REQUIRED']);
    for(const name of LEGACY_GATES) {
      const status=legacy.gates?.[name]?.status;
      if(status==='FAILED') return result('FAILED',[`LEGACY_${name}_FAILED`]);
      const staticOK=(name==='Motion'&&!shot.motion.actor)||(name==='Interaction'&&!shot.motion.interaction);
      if(status!=='VERIFIED'&&!(status==='N/A - Static Scene'&&staticOK)) return result('BLOCKED',[`LEGACY_${name}_NOT_VERIFIED`]);
    }
    checks.push('all seven legacy gate statuses retained; canonical wrapper needs a trusted native importer');
    const reviewArtifact=await verifyArtifact(root,bundle.review);
    if(!reviewArtifact.ok) return result('BLOCKED',['VISUAL_REVIEW_REQUIRED:'+reviewArtifact.reason]);
    const review=JSON.parse(reviewArtifact.data.toString('utf8'));
    if(review.schema!=='khosan.visual-review/0.1-draft') return result('BLOCKED',['REVIEW_SCHEMA_UNSUPPORTED']);
    if(review.capture_sha256!==sha256JSON(cap)) return result('STALE',['REVIEW_FOR_DIFFERENT_CAPTURE']);
    if(review.builder_id!==cap.builder_id||review.reviewer_id===cap.builder_id||!nonempty(review.reviewer_id)||review.review_mode!=='separate-review') return result('BLOCKED',['INDEPENDENT_REVIEW_REQUIRED']);
    if(!Array.isArray(review.inspected_artifact_ids)||!Array.isArray(review.observations)||!review.observations.length||!review.observations.every(nonempty)) return result('BLOCKED',['OBSERVED_VISUAL_REVIEW_REQUIRED']);
    const requiredIDs=cap.artifacts.filter(a=>['frame','reference','motion-clip','motion-strip'].includes(a.kind)).map(a=>a.artifact_id);
    if(!requiredIDs.every(id=>review.inspected_artifact_ids.includes(id))) return result('BLOCKED',['UNSEEN_REQUIRED_EVIDENCE']);
    if(!Array.isArray(review.issues)||review.issues.some(i=>!['critical','major','minor'].includes(i.severity)||!['open','resolved'].includes(i.status)||!nonempty(i.observed))) return result('BLOCKED',['ISSUE_RECORDS_INVALID']);
    if(review.issues.some(i=>i.status==='open'&&['critical','major'].includes(i.severity))) return result('FAILED',['OPEN_BLOCKING_VISUAL_ISSUE']);
    if(review.verdict==='revise') return result('FAILED',['CRITIC_REQUESTED_REVISION']);
    if(review.verdict!=='accept') return result('BLOCKED',['CRITIC_HAS_NOT_ACCEPTED']);
    checks.push('declared separate visual review bound to the current capture and required evidence');
    return result('READY_FOR_HOST_REVIEW',[],checks);
  } catch(error) {return result('FAILED',['INVALID_EVIDENCE_DATA:'+error.message]);}
}
