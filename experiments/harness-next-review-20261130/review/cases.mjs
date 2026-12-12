/** Synthetic parser/policy cases only. No image, GPU or human-review proof. */
import {mkdtemp, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {sha256Bytes, sha256JSON} from '../source/hash.mjs';
import {saveArtifact} from '../source/evidence.mjs';
import {assessCandidate, LEGACY_GATES} from '../source/gates.mjs';
import {authorizePatch} from '../source/agent-policy.mjs';

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64');
const H = 'a'.repeat(64);
const framing = {center:[0.5,0.45],center_tolerance:[0.1,0.1],area_range:[0.18,0.62],min_visible_fraction:0.9,safe_rect:[0.05,0.05,0.95,0.95]};

async function fixture(changeProbe = false) {
  const root = await mkdtemp(join(tmpdir(), 'khosan-review-fixture-'));
  try {
    const contract = {
      schema:'khosan.shot-contract/0.1-draft',project_id:'fixture',set_id:'fixture',revision:'test-only',seed:1,
      rollout:'shadow',renderer:'raw-webgl2',
      canonical_context:{unit:'cm',up:'+Z',forward:'+X',left:'+Y',pivot:'bottom_center'},
      intent:{hero_shot_id:'S01'},source_lock:{build_sha256:H,geometry_sha256:H,collision_sha256:H},
      references:[{reference_id:'R01',path:'reference.png',sha256:sha256Bytes(PNG),source:'fixture://not-a-real-scene',permission:'synthetic test',authority:'designed',observations:['TEST ONLY; not visual approval']}],
      look:{style_id:'fixture',coordinate_space:'webgl-y-up',sun_direction:[1,1,0],sun_color_linear:[1,1,1],sky_color_linear:[0.5,0.5,0.5],exposure:1,fog_density:0,bloom_strength:0,tone_mapping:'fixture'},
      shots:[{shot_id:'S01',camera_id:'C01',purpose:'Synthetic evidence-binding test',target_ids:['house'],fps:{numerator:30,denominator:1},duration_frames:2,review_frames:[0],reference_ids:['R01'],profiles:[{profile_id:'P01',width:1,height:1,quality_profile:'fixture',framing}],motion:{camera:false,environment:false,actor:false,interaction:false},details:[{detail_id:'eave',target_id:'house',minimum_projected_px:3,reason:'Synthetic input, not a measured image'}],overrides:[]}]
    };
    const identity = {contract_sha256:sha256JSON(contract),...contract.source_lock};
    const scope = {shot_id:'S01',profile_id:'P01'};
    const artifacts = [];
    const add = async (artifact_id, kind, name, value, extra = {}) => {
      const bytes = Buffer.isBuffer(value) ? value : Buffer.from(JSON.stringify(value));
      const a = {artifact_id,kind,...await saveArtifact(root,name,bytes),...extra};
      artifacts.push(a);
      return a;
    };
    await add('ref','reference','reference.png',PNG,{reference_id:'R01'});
    const frame = await add('frame','frame','frame.png',PNG,{frame:0});
    const expectedJobKey = sha256JSON({contract_sha256:identity.contract_sha256,...scope,frame:0});
    const probe = {
      authority:'measured',frame:0,target_ids:['house'],
      framing:{center:[0.5,0.45],area:0.25,visible_fraction:0.98,bbox:[0.25,0.2,0.75,0.7]},
      details:[{detail_id:'eave',target_id:'house',projected_px:4}],
      // Additional provenance demonstrates a contradictory probe is ignored.
      // These are proposed binding fields, NOT fields enforced by v0.1.
      identity,scope,camera_id:'C01',job_key:expectedJobKey,frame_sha256:frame.sha256
    };
    if (changeProbe) probe.job_key = 'b'.repeat(64);
    await add('probe','probe','probe.json',probe,{frame:0});
    await add('old-audit','legacy-audit','legacy.json',{fixture:true});
    // 'native' below intentionally exercises a nominal metadata path, not native capture.
    const capture = {schema:'khosan.capture/0.1-draft',capture_kind:'native',builder_id:'fixture-builder',identity,scope,runtime:{renderer:'raw-webgl2',browser:'TEST ONLY',gpu:'TEST ONLY',driver:'TEST ONLY',hardware_accelerated:true,width:1,height:1,quality_profile:'fixture'},artifacts};
    const legacy = {schema:'khosan.legacy-receipt/0.1-draft',identity,scope,source_artifact_id:'old-audit',gates:Object.fromEntries(LEGACY_GATES.map(k=>[k,{status:['Motion','Interaction'].includes(k)?'N/A - Static Scene':'VERIFIED'}]))};
    const review = {schema:'khosan.visual-review/0.1-draft',capture_sha256:sha256JSON(capture),builder_id:'fixture-builder',reviewer_id:'fixture-reviewer',review_mode:'separate-review',verdict:'accept',inspected_artifact_ids:['ref','frame'],observations:['Synthetic parser fixture only; no actual visual review'],issues:[]};
    const bundle = {schema:'khosan.candidate-bundle/0.1-draft',capture,legacy_receipt:await saveArtifact(root,'legacy-receipt.json',Buffer.from(JSON.stringify(legacy))),review:await saveArtifact(root,'review.json',Buffer.from(JSON.stringify(review)))};
    return {root,contract,capture,bundle,expectedJobKey};
  } catch (error) {
    await rm(root,{recursive:true,force:true});
    throw error;
  }
}

async function gateCase({badProbe=false,changeCapture}={}) {
  const f = await fixture(badProbe);
  try {
    changeCapture?.(f.capture);
    return await assessCandidate(f.contract,f.bundle,f.root);
  } finally {
    await rm(f.root,{recursive:true,force:true});
  }
}

function patchFixture() {
  return {
    context:{write_enabled:true,revision:'r1',allowed_files:['scene.mjs'],allowed_targets:['house'],evidence_ids:['frame-0'],allowed_categories:['geometry'],protected_files:['AGENTS.md']},
    patch:{issue_id:'I01',hypothesis:'Improve a visible eave',expected_effect:'Visible eave thickness',base_revision:'r1',files:['scene.mjs'],target_ids:['house'],evidence_ids:['frame-0'],categories:['geometry'],retest_jobs:['S01-P01-f0'],overrides:[]}
  };
}

export async function runCases() {
  const nominal = await gateCase();
  const stale = await gateCase({changeCapture:c=>{c.identity={...c.identity,build_sha256:'c'.repeat(64)};}});
  const explicitFixture = await gateCase({changeCapture:c=>{c.capture_kind='fixture';}});
  const wrongProbeJob = await gateCase({badProbe:true});
  const retest = patchFixture();
  retest.patch.retest_jobs=['JOB_THAT_DOES_NOT_EXIST'];
  const retestResult = authorizePatch(retest.patch,retest.context);
  const override = patchFixture();
  override.patch.overrides=[{target_id:'off-scope-object',type:'position',from_frame:0,to_frame:1,reason:'Synthetic scope-escape test',approved_by:'fixture-only',approval_sha256:H}];
  const overrideResult = authorizePatch(override.patch,override.context);
  const malformed = patchFixture();
  malformed.patch.files='scene.mjs';
  let malformedResult;
  try {malformedResult={threw:false,...authorizePatch(malformed.patch,malformed.context)};}
  catch (error) {malformedResult={threw:true,error_name:error.name,error_message:error.message};}
  return {
    schema:'khosan.harness-review-cases/1',fixture_only:true,production_release_allowed:false,visual_quality_verified:false,
    controls:[
      {id:'C01',name:'Nominal metadata fixture',actual:nominal,matched:nominal.status==='READY_FOR_HOST_REVIEW'&&nominal.release_allowed===false&&nominal.visual_quality_verified===false},
      {id:'C02',name:'Stale outer identity',actual:stale,matched:stale.status==='STALE'},
      {id:'C03',name:'Explicit fixture rejected',actual:explicitFixture,matched:explicitFixture.status==='BLOCKED'}
    ],
    findings:[
      {id:'HN-R01',priority:'P1',name:'Probe job binding is not enforced',expected:'Reject contradictory or absent per-probe job/frame binding before host readiness',actual:wrongProbeJob,safety_expectation_met:wrongProbeJob.status!=='READY_FOR_HOST_REVIEW',qualification:'job_key is a proposed field ignored by v0.1; this is a missing binding contract, not a broken implementation of an existing field'},
      {id:'HN-R02',priority:'P1',name:'Retest job need not exist',expected:'Return allowed=false when a retest job is not in the trusted affected-job plan',actual:retestResult,safety_expectation_met:retestResult.allowed===false},
      {id:'HN-R03',priority:'P1',name:'Override target can leave authorized scope',expected:'Return allowed=false for an override target outside allowed_targets without a host-verified exception',actual:overrideResult,safety_expectation_met:overrideResult.allowed===false},
      {id:'HN-R04',priority:'P2',name:'Malformed list throws instead of returning a denial',expected:'Return allowed=false with reasons for invalid list input, without throwing',actual:malformedResult,safety_expectation_met:malformedResult.threw===false&&malformedResult.allowed===false}
    ]
  };
}
